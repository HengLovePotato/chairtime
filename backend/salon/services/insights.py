"""Read-side calculations: the day sheet, the "due back" list and the team report."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import QuerySet

from accounts.models import User

from ..models import (
    ACTIVE_STATUSES,
    BLOCKING_STATUSES,
    Appointment,
    AppointmentStatus,
    Client,
    SalonSettings,
    TimeOff,
    WorkingHours,
)
from .availability import Interval, day_bounds, local_datetime, working_intervals

# ---------------------------------------------------------------------------------------------
# Day sheet
# ---------------------------------------------------------------------------------------------


@dataclass
class Block:
    """Something drawn on the day grid, positioned in minutes from the grid start."""

    top: int
    height: int
    kind: str  # appointment | off | closed
    appointment: Appointment | None = None
    label: str = ""


@dataclass
class Column:
    staff: User
    blocks: list[Block] = field(default_factory=list)
    booked_minutes: int = 0
    working_minutes: int = 0

    @property
    def utilisation(self) -> int:
        if not self.working_minutes:
            return 0
        return round(100 * self.booked_minutes / self.working_minutes)


@dataclass
class DaySheet:
    day: date
    grid_start: datetime
    grid_end: datetime
    columns: list[Column]
    hours: list[tuple[int, str]]  # (minutes from grid start, "09:00")
    inactive: list[Appointment] = field(default_factory=list)  # cancelled and no-shows

    @property
    def total_minutes(self) -> int:
        return int((self.grid_end - self.grid_start).total_seconds() // 60)


def _minutes(a: datetime, b: datetime) -> int:
    return int((b - a).total_seconds() // 60)


def day_sheet(day: date, salon: SalonSettings, staff: list[User]) -> DaySheet:
    tz = salon.tz
    bounds = day_bounds(day, tz)
    hours_by_staff: dict[int, list[Interval]] = {}
    for member in staff:
        blocks = WorkingHours.objects.filter(staff=member, weekday=day.weekday()).values_list(
            "start_time", "end_time"
        )
        hours_by_staff[member.pk] = working_intervals(day, tz, blocks)

    appointments = list(
        Appointment.objects.filter(
            staff__in=staff, starts_at__lt=bounds.end, ends_at__gt=bounds.start
        )
        .select_related("client", "service", "staff")
        .order_by("starts_at")
    )
    inactive = [a for a in appointments if a.status not in BLOCKING_STATUSES]
    appointments = [a for a in appointments if a.status in BLOCKING_STATUSES]
    all_working = [i for intervals in hours_by_staff.values() for i in intervals]
    starts = [i.start for i in all_working] + [a.starts_at for a in appointments]
    ends = [i.end for i in all_working] + [a.blocked_until for a in appointments]
    grid_start = min([*starts, local_datetime(day, time(9), tz)])
    grid_end = max([*ends, local_datetime(day, time(18), tz)])
    # Snap the grid to whole hours in local time.
    local_start = grid_start.astimezone(tz)
    grid_start = grid_start - timedelta(minutes=local_start.minute, seconds=local_start.second)
    local_end = grid_end.astimezone(tz)
    if local_end.minute or local_end.second:
        grid_end = grid_end + timedelta(minutes=60 - local_end.minute, seconds=-local_end.second)
    grid_start, grid_end = max(grid_start, bounds.start), min(grid_end, bounds.end)

    time_off = TimeOff.objects.filter(
        staff__in=staff, starts_at__lt=grid_end, ends_at__gt=grid_start
    )
    columns: list[Column] = []
    for member in staff:
        column = Column(member)
        working = hours_by_staff[member.pk]
        column.working_minutes = sum(_minutes(i.start, i.end) for i in working)
        # Closed stretches: the grid minus working intervals.
        cursor = grid_start
        for interval in [*working, Interval(grid_end, grid_end)]:
            if interval.start > cursor:
                column.blocks.append(
                    Block(_minutes(grid_start, cursor), _minutes(cursor, interval.start), "closed")
                )
            cursor = max(cursor, interval.end)
        for off in time_off:
            if off.staff_id != member.pk:
                continue
            start, end = max(off.starts_at, grid_start), min(off.ends_at, grid_end)
            column.blocks.append(
                Block(
                    _minutes(grid_start, start),
                    _minutes(start, end),
                    "off",
                    label=off.reason or "Time off",
                )
            )
        for appt in appointments:
            if appt.staff_id != member.pk:
                continue
            start, end = max(appt.starts_at, grid_start), min(appt.ends_at, grid_end)
            column.blocks.append(
                Block(
                    _minutes(grid_start, start), max(_minutes(start, end), 10), "appointment", appt
                )
            )
            column.booked_minutes += appt.duration_minutes
        columns.append(column)

    hours: list[tuple[int, str]] = []
    cursor = grid_start
    while cursor < grid_end:
        hours.append((_minutes(grid_start, cursor), f"{cursor.astimezone(tz):%H:%M}"))
        cursor += timedelta(hours=1)
    return DaySheet(day, grid_start, grid_end, columns, hours, inactive)


# ---------------------------------------------------------------------------------------------
# Due back
# ---------------------------------------------------------------------------------------------


@dataclass
class DueBack:
    client: Client
    service_name: str
    last_visit: date
    due_on: date
    stylist: str

    def days_overdue(self, today: date) -> int:
        return (today - self.due_on).days


def due_back(
    *,
    today: date,
    salon: SalonSettings,
    now: datetime,
    window_days: int = 7,
    max_overdue_days: int = 60,
) -> list[DueBack]:
    """Clients whose usual return interval has passed (or passes within ``window_days``)
    and who have nothing booked yet: the reception's call list. Clients more than
    ``max_overdue_days`` past due are treated as lapsed and left off."""
    tz = salon.tz
    completed: QuerySet[Appointment] = (
        Appointment.objects.filter(
            status=AppointmentStatus.COMPLETED, service__rebook_after_days__isnull=False
        )
        .select_related("client", "service", "staff")
        .order_by("client_id", "service_id", "-starts_at")
    )
    upcoming = set(
        Appointment.objects.filter(status__in=ACTIVE_STATUSES, starts_at__gte=now).values_list(
            "client_id", flat=True
        )
    )
    latest: dict[tuple[int, int], Appointment] = {}
    for appt in completed:
        latest.setdefault((appt.client_id, appt.service_id), appt)

    results: dict[int, DueBack] = {}
    horizon = today + timedelta(days=window_days)
    for appt in latest.values():
        if appt.client_id in upcoming:
            continue
        last = appt.starts_at.astimezone(tz).date()
        assert appt.service.rebook_after_days is not None
        due = last + timedelta(days=appt.service.rebook_after_days)
        if due > horizon or (today - due).days > max_overdue_days:
            continue
        candidate = DueBack(appt.client, appt.service.name, last, due, str(appt.staff))
        current = results.get(appt.client_id)
        if current is None or candidate.due_on < current.due_on:
            results[appt.client_id] = candidate
    return sorted(results.values(), key=lambda d: (d.due_on, d.client.full_name))


# ---------------------------------------------------------------------------------------------
# Team report
# ---------------------------------------------------------------------------------------------


@dataclass
class StaffReport:
    staff: User
    working_minutes: int = 0
    booked_minutes: int = 0
    completed: int = 0
    no_shows: int = 0
    cancellations: int = 0
    late_cancellations: int = 0
    revenue: Decimal = Decimal("0")

    @property
    def utilisation(self) -> int:
        return (
            round(100 * self.booked_minutes / self.working_minutes) if self.working_minutes else 0
        )

    @property
    def no_show_rate(self) -> int:
        attended_or_not = self.completed + self.no_shows
        return round(100 * self.no_shows / attended_or_not) if attended_or_not else 0


@dataclass
class Report:
    start: date
    end: date
    rows: list[StaffReport]
    services: list[tuple[str, int, Decimal]]

    @property
    def totals(self) -> StaffReport:
        total = StaffReport(staff=User(display_name="All team"))
        for row in self.rows:
            total.working_minutes += row.working_minutes
            total.booked_minutes += row.booked_minutes
            total.completed += row.completed
            total.no_shows += row.no_shows
            total.cancellations += row.cancellations
            total.late_cancellations += row.late_cancellations
            total.revenue += row.revenue
        return total


def team_report(start: date, end: date, salon: SalonSettings, staff: list[User]) -> Report:
    """Utilisation (booked ÷ rostered minutes, net of time off), outcomes and takings for the
    local dates ``start``..``end`` inclusive."""
    tz = salon.tz
    window = Interval(day_bounds(start, tz).start, day_bounds(end, tz).end)
    rows = {member.pk: StaffReport(member) for member in staff}

    hours: dict[int, list[tuple[int, time, time]]] = defaultdict(list)
    for wh in WorkingHours.objects.filter(staff__in=staff):
        hours[wh.staff_id].append((wh.weekday, wh.start_time, wh.end_time))
    offs: dict[int, list[Interval]] = defaultdict(list)
    for record in TimeOff.objects.filter(
        staff__in=staff, starts_at__lt=window.end, ends_at__gt=window.start
    ):
        offs[record.staff_id].append(Interval(record.starts_at, record.ends_at))

    day = start
    while day <= end:
        for member in staff:
            blocks = [(s, e) for wd, s, e in hours[member.pk] if wd == day.weekday()]
            for interval in working_intervals(day, tz, blocks):
                minutes = _minutes(interval.start, interval.end)
                for gap in offs[member.pk]:
                    if gap.overlaps(interval):
                        minutes -= _minutes(
                            max(gap.start, interval.start), min(gap.end, interval.end)
                        )
                rows[member.pk].working_minutes += max(minutes, 0)
        day += timedelta(days=1)

    by_service: dict[str, list[Any]] = defaultdict(lambda: [0, Decimal("0")])
    for appt in Appointment.objects.filter(
        staff__in=staff, starts_at__gte=window.start, starts_at__lt=window.end
    ).select_related("service"):
        row = rows[appt.staff_id]
        if appt.status in BLOCKING_STATUSES:
            row.booked_minutes += appt.duration_minutes
        if appt.status == AppointmentStatus.COMPLETED:
            row.completed += 1
            row.revenue += appt.price
            by_service[appt.service.name][0] += 1
            by_service[appt.service.name][1] += appt.price
        elif appt.status == AppointmentStatus.NO_SHOW:
            row.no_shows += 1
        elif appt.status == AppointmentStatus.CANCELLED:
            row.cancellations += 1
            row.late_cancellations += int(appt.late_cancellation)
    services = sorted(
        ((name, count, revenue) for name, (count, revenue) in by_service.items()),
        key=lambda s: (-s[1], s[0]),
    )
    return Report(start, end, list(rows.values()), services)
