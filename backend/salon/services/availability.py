"""Which start times can be booked, and why a given start time can't.

The pure functions at the top (``Interval``, ``working_intervals``, ``free_starts``) know
nothing about Django and are unit-tested directly. ``find_slots`` and ``check_slot`` read the
database and apply the salon's policy (notice, horizon, skills, hours, time off, bookings).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from accounts.models import User

from ..models import (
    BLOCKING_STATUSES,
    Appointment,
    SalonSettings,
    Service,
    StaffService,
    TimeOff,
    WorkingHours,
)
from .errors import SlotUnavailable

# ---------------------------------------------------------------------------------------------
# Pure core
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, order=True)
class Interval:
    start: datetime
    end: datetime

    def overlaps(self, other: Interval) -> bool:
        return self.start < other.end and other.start < self.end

    def contains(self, other: Interval) -> bool:
        return self.start <= other.start and other.end <= self.end


def local_datetime(day: date, at: time, tz: ZoneInfo) -> datetime:
    """Wall-clock time on ``day`` in ``tz`` as an aware UTC datetime.

    Times that don't exist (spring-forward gap) resolve forwards, times that occur twice
    (fall-back) take the first occurrence, which is what a rota-writer means.
    """
    naive = datetime.combine(day, at)
    aware = naive.replace(tzinfo=tz, fold=0)
    # Round-trip through UTC: a non-existent wall time comes back shifted by the gap.
    return aware.astimezone(UTC)


def day_bounds(day: date, tz: ZoneInfo) -> Interval:
    return Interval(
        local_datetime(day, time(0), tz), local_datetime(day + timedelta(days=1), time(0), tz)
    )


def working_intervals(
    day: date, tz: ZoneInfo, blocks: Iterable[tuple[time, time]]
) -> list[Interval]:
    """Turn the rota blocks for ``day``'s weekday into merged UTC intervals."""
    intervals = sorted(
        Interval(local_datetime(day, start, tz), local_datetime(day, end, tz))
        for start, end in blocks
        if end > start
    )
    merged: list[Interval] = []
    for interval in intervals:
        if merged and interval.start <= merged[-1].end:
            last = merged.pop()
            merged.append(Interval(last.start, max(last.end, interval.end)))
        else:
            merged.append(interval)
    return merged


def _first_aligned(start: datetime, step: int, tz: ZoneInfo) -> datetime:
    """First instant >= ``start`` whose local wall-clock minute is a multiple of ``step``."""
    local = start.astimezone(tz)
    minutes = local.hour * 60 + local.minute
    remainder = minutes % step
    aligned = start.replace(second=0, microsecond=0)
    if remainder or local.second or local.microsecond:
        aligned += timedelta(minutes=step - remainder)
    return aligned


def free_starts(
    *,
    working: Sequence[Interval],
    busy: Sequence[Interval],
    duration: int,
    buffer: int,
    step: int,
    earliest: datetime,
    tz: ZoneInfo,
) -> list[datetime]:
    """Every start time where the service fits inside a working block and its chair time
    (service plus buffer) overlaps nothing busy.

    The service itself must finish by the end of the block; the clean-up buffer may run past
    closing time but never into another booking.
    """
    service = timedelta(minutes=duration)
    chair = timedelta(minutes=duration + buffer)
    busy_sorted = sorted(busy)
    starts: list[datetime] = []
    for block in working:
        cursor = _first_aligned(max(block.start, earliest), step, tz)
        while cursor + service <= block.end:
            needed = Interval(cursor, cursor + chair)
            clash = next((b for b in busy_sorted if b.overlaps(needed)), None)
            if clash is None:
                starts.append(cursor)
                cursor += timedelta(minutes=step)
            else:
                # Jump past the clash, then realign to the step grid.
                cursor = _first_aligned(max(clash.end, cursor + timedelta(minutes=step)), step, tz)
    return starts


# ---------------------------------------------------------------------------------------------
# Database-backed policy
# ---------------------------------------------------------------------------------------------


@dataclass
class Slot:
    start: datetime
    end: datetime
    staff_ids: list[int] = field(default_factory=list)


@dataclass
class StaffDay:
    """Everything needed to decide one stylist's availability on one day."""

    staff: User
    duration: int
    working: list[Interval]
    busy: list[Interval]
    booked_minutes: int


def earliest_start(now: datetime, salon: SalonSettings, *, online: bool) -> datetime:
    """Online clients need the minimum notice; the front desk can book from now on
    (rounded down to the step, so a walk-in can take the current slot)."""
    if online:
        return now + timedelta(minutes=salon.min_notice_minutes)
    step = salon.slot_step_minutes
    local = now.astimezone(salon.tz)
    floored = local.replace(second=0, microsecond=0) - timedelta(
        minutes=(local.hour * 60 + local.minute) % step
    )
    return floored.astimezone(UTC)


def bookable_staff(service: Service) -> list[tuple[User, int]]:
    """Active, bookable team members who perform ``service``, with their duration."""
    skills = (
        StaffService.objects.filter(
            service=service, staff__is_active=True, staff__takes_bookings=True
        )
        .select_related("staff", "service")
        .order_by("staff__display_name")
    )
    return [(skill.staff, skill.duration) for skill in skills]


def staff_day(
    staff: User,
    duration: int,
    day: date,
    salon: SalonSettings,
    *,
    exclude_appointment_id: int | None = None,
) -> StaffDay:
    tz = salon.tz
    bounds = day_bounds(day, tz)
    blocks = WorkingHours.objects.filter(staff=staff, weekday=day.weekday()).values_list(
        "start_time", "end_time"
    )
    working = working_intervals(day, tz, blocks)
    window = Interval(bounds.start - timedelta(hours=12), bounds.end + timedelta(hours=12))
    appointments = Appointment.objects.filter(
        staff=staff,
        status__in=BLOCKING_STATUSES,
        starts_at__lt=window.end,
        blocked_until__gt=window.start,
    )
    if exclude_appointment_id is not None:
        appointments = appointments.exclude(pk=exclude_appointment_id)
    busy = [Interval(a.starts_at, a.blocked_until) for a in appointments]
    booked = sum(
        int((min(a.ends_at, bounds.end) - max(a.starts_at, bounds.start)).total_seconds() // 60)
        for a in appointments
        if a.starts_at < bounds.end and a.ends_at > bounds.start
    )
    off = TimeOff.objects.filter(
        staff=staff, starts_at__lt=window.end, ends_at__gt=window.start
    ).values_list("starts_at", "ends_at")
    busy.extend(Interval(s, e) for s, e in off)
    return StaffDay(staff, duration, working, busy, booked)


def find_slots(
    service: Service,
    day: date,
    *,
    now: datetime,
    staff: User | None = None,
    online: bool = False,
    salon: SalonSettings | None = None,
    exclude_appointment_id: int | None = None,
) -> list[Slot]:
    """Bookable start times for ``service`` on local ``day``, by one stylist or anyone.

    For "anyone", each slot lists the stylists free at that time, least-booked first, so
    the first one is the fair pick. ``exclude_appointment_id`` ignores one appointment, so
    moving it can offer times that overlap where it is now.
    """
    salon = salon or SalonSettings.load()
    tz = salon.tz
    today = now.astimezone(tz).date()
    if day < today:
        return []
    if online and (day - today).days > salon.booking_horizon_days:
        return []
    if not service.is_active or (online and not service.online_bookable):
        return []

    candidates = bookable_staff(service)
    if staff is not None:
        candidates = [(s, d) for s, d in candidates if s.pk == staff.pk]

    earliest = earliest_start(now, salon, online=online)
    days = [
        staff_day(s, d, day, salon, exclude_appointment_id=exclude_appointment_id)
        for s, d in candidates
    ]
    days.sort(key=lambda sd: (sd.booked_minutes, sd.staff.display_name))

    by_start: dict[datetime, Slot] = {}
    for sd in days:
        for start in free_starts(
            working=sd.working,
            busy=sd.busy,
            duration=sd.duration,
            buffer=service.buffer_minutes,
            step=salon.slot_step_minutes,
            earliest=earliest,
            tz=tz,
        ):
            slot = by_start.setdefault(start, Slot(start, start + timedelta(minutes=sd.duration)))
            slot.staff_ids.append(sd.staff.pk)
    return [by_start[k] for k in sorted(by_start)]


def check_slot(
    *,
    staff: User,
    service: Service,
    start: datetime,
    now: datetime,
    online: bool,
    salon: SalonSettings,
    exclude_appointment_id: int | None = None,
    enforce_notice: bool = True,
) -> tuple[datetime, datetime]:
    """Raise ``SlotUnavailable`` with a specific code unless ``staff`` can do ``service`` at
    ``start``. Returns ``(ends_at, blocked_until)``."""
    if not service.is_active:
        raise SlotUnavailable("service_inactive", "This service is no longer offered.")
    if online and not service.online_bookable:
        raise SlotUnavailable("service_not_online", "This service can only be booked in person.")
    if not staff.is_active or not staff.takes_bookings:
        raise SlotUnavailable("staff_unavailable", f"{staff} isn't taking bookings.")
    skill = StaffService.objects.filter(staff=staff, service=service).first()
    if skill is None:
        raise SlotUnavailable("service_not_offered", f"{staff} doesn't do {service}.")

    tz = salon.tz
    if enforce_notice and start < earliest_start(now, salon, online=online):
        if online:
            raise SlotUnavailable(
                "too_soon",
                f"Online bookings need at least {salon.min_notice_minutes} minutes' notice.",
            )
        raise SlotUnavailable("in_past", "That time has already passed.")
    day = start.astimezone(tz).date()
    if online and (day - now.astimezone(tz).date()).days > salon.booking_horizon_days:
        raise SlotUnavailable("too_far", f"Bookings open {salon.booking_horizon_days} days ahead.")

    duration = skill.duration
    ends_at = start + timedelta(minutes=duration)
    blocked_until = ends_at + timedelta(minutes=service.buffer_minutes)
    sd = staff_day(staff, duration, day, salon, exclude_appointment_id=exclude_appointment_id)
    if not any(block.contains(Interval(start, ends_at)) for block in sd.working):
        raise SlotUnavailable("outside_hours", f"{staff} isn't working then.")
    needed = Interval(start, blocked_until)
    off = TimeOff.objects.filter(staff=staff, starts_at__lt=blocked_until, ends_at__gt=start)
    if off.exists():
        raise SlotUnavailable("time_off", f"{staff} is off at that time.")
    if any(b.overlaps(needed) for b in sd.busy):
        raise SlotUnavailable("overlap", f"{staff} already has an appointment then.")
    return ends_at, blocked_until
