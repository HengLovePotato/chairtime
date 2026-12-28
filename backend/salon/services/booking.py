"""Creating and moving appointments safely.

Two layers stop double-booking: each booking locks the stylist's row (``SELECT … FOR
UPDATE``) so bookings for one stylist run one at a time and re-check availability, and the
``appointment_no_double_booking`` exclusion constraint rejects anything that still slips
through. Constraint violations are translated into ``SlotUnavailable``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NoReturn

from django.db import IntegrityError, transaction

from accounts.models import User

from ..models import (
    Appointment,
    AppointmentEvent,
    AppointmentStatus,
    Client,
    SalonSettings,
    Service,
    Source,
)
from .availability import bookable_staff, check_slot, find_slots
from .errors import DomainError, NotPermitted, SlotUnavailable, TransitionNotAllowed

EXCLUSION_VIOLATION = "23P01"


def is_exclusion_violation(error: IntegrityError) -> bool:
    cause = error.__cause__
    return getattr(cause, "sqlstate", None) == EXCLUSION_VIOLATION


def fmt_local(moment: datetime, salon: SalonSettings) -> str:
    local = moment.astimezone(salon.tz)
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"


def actor_label(actor: User | None, *, by_client: bool = False) -> str:
    if by_client:
        return "Client (online)"
    return str(actor) if actor is not None else "System"


def record_event(
    appointment: Appointment,
    kind: str,
    *,
    at: datetime,
    actor: User | None = None,
    by_client: bool = False,
    from_status: str = "",
    to_status: str = "",
    detail: str = "",
) -> AppointmentEvent:
    return AppointmentEvent.objects.create(
        appointment=appointment,
        kind=kind,
        actor=actor,
        actor_label=actor_label(actor, by_client=by_client),
        from_status=from_status,
        to_status=to_status,
        detail=detail[:300],
        at=at,
    )


# ---------------------------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------------------------


@dataclass
class ClientStanding:
    completed_visits: int
    no_shows: int
    late_cancellations: int
    flagged: bool


def client_standing(client: Client, *, now: datetime, salon: SalonSettings) -> ClientStanding:
    """No-shows and late cancellations in the last 365 days decide the flag."""
    since = now - timedelta(days=365)
    visits = client.appointments.all()
    no_shows = visits.filter(status=AppointmentStatus.NO_SHOW, starts_at__gte=since).count()
    late = visits.filter(
        status=AppointmentStatus.CANCELLED, late_cancellation=True, starts_at__gte=since
    ).count()
    completed = visits.filter(status=AppointmentStatus.COMPLETED).count()
    return ClientStanding(
        completed_visits=completed,
        no_shows=no_shows,
        late_cancellations=late,
        flagged=no_shows >= salon.no_show_flag_threshold,
    )


def find_or_create_online_client(
    *, first_name: str, last_name: str, email: str, phone: str
) -> Client:
    """Match returning clients by email so their history follows them."""
    email = email.strip().lower()
    client = Client.objects.filter(email__iexact=email).first()
    if client is None:
        return Client.objects.create(
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            email=email,
            phone=phone.strip(),
        )
    if phone and not client.phone:
        client.phone = phone.strip()
        client.save(update_fields=["phone", "updated_at"])
    return client


# ---------------------------------------------------------------------------------------------
# Booking
# ---------------------------------------------------------------------------------------------


def book(
    *,
    service: Service,
    start: datetime,
    client: Client,
    now: datetime,
    staff: User | None = None,
    source: str = Source.DESK,
    actor: User | None = None,
    notes: str = "",
    client_note: str = "",
) -> Appointment:
    """Book ``client`` for ``service`` at ``start`` with ``staff`` (or the fairest free
    stylist when ``staff`` is None)."""
    salon = SalonSettings.load()
    online = source == Source.ONLINE
    if online and not salon.online_booking_enabled:
        raise DomainError("online_booking_closed", "Online booking is switched off right now.")
    if online and client_standing(client, now=now, salon=salon).flagged:
        # Deliberately vague: the public page must not reveal a client's history.
        raise DomainError(
            "call_to_book", "We couldn't book this online. Please call the salon to book."
        )

    if staff is None:
        day = start.astimezone(salon.tz).date()
        slot = next(
            (s for s in find_slots(service, day, now=now, online=online) if s.start == start),
            None,
        )
        if slot is None:
            _explain_no_slot(service, start, now=now, online=online, salon=salon)
        candidate_ids = slot.staff_ids
    else:
        candidate_ids = [staff.pk]

    last_error: SlotUnavailable | None = None
    for staff_id in candidate_ids:
        try:
            return _book_with(
                staff_id=staff_id,
                service=service,
                start=start,
                client=client,
                now=now,
                source=source,
                actor=actor,
                notes=notes,
                client_note=client_note,
                salon=salon,
            )
        except SlotUnavailable as error:
            last_error = error
    assert last_error is not None
    raise last_error


#: Refusals that don't depend on which stylist is asked.
POLICY_CODES = frozenset(
    {"too_soon", "too_far", "in_past", "service_inactive", "service_not_online"}
)


def _explain_no_slot(
    service: Service, start: datetime, *, now: datetime, online: bool, salon: SalonSettings
) -> NoReturn:
    """Nobody is free at ``start``: say why when the reason is a booking rule."""
    candidates = bookable_staff(service)
    if candidates:
        try:
            check_slot(
                staff=candidates[0][0],
                service=service,
                start=start,
                now=now,
                online=online,
                salon=salon,
            )
        except SlotUnavailable as error:
            if error.code in POLICY_CODES:
                raise
    raise SlotUnavailable("overlap", "That time is no longer available.")


@transaction.atomic
def _book_with(
    *,
    staff_id: int,
    service: Service,
    start: datetime,
    client: Client,
    now: datetime,
    source: str,
    actor: User | None,
    notes: str,
    client_note: str,
    salon: SalonSettings,
) -> Appointment:
    staff = User.objects.select_for_update().get(pk=staff_id)
    online = source == Source.ONLINE
    ends_at, blocked_until = check_slot(
        staff=staff, service=service, start=start, now=now, online=online, salon=salon
    )
    try:
        with transaction.atomic():
            appointment = Appointment.objects.create(
                client=client,
                staff=staff,
                service=service,
                starts_at=start,
                ends_at=ends_at,
                blocked_until=blocked_until,
                status=AppointmentStatus.BOOKED,
                source=source,
                price=service.price,
                notes=notes,
                client_note=client_note,
                created_by=actor,
                status_changed_at=now,
            )
    except IntegrityError as error:
        if is_exclusion_violation(error):
            raise SlotUnavailable("overlap", f"{staff} already has an appointment then.") from error
        raise
    record_event(
        appointment,
        "booked",
        at=now,
        actor=actor,
        by_client=online,
        to_status=AppointmentStatus.BOOKED,
        detail=f"{service} with {staff}, {fmt_local(start, salon)}",
    )
    return appointment


@transaction.atomic
def reschedule(
    appointment_id: int,
    *,
    start: datetime,
    now: datetime,
    staff: User | None = None,
    actor: User | None = None,
    by_client: bool = False,
) -> Appointment:
    """Move a booked or confirmed appointment. Clients can do this up to the cancellation
    cut-off and their new time follows the online rules; a client move needs re-confirming."""
    salon = SalonSettings.load()
    appointment = (
        Appointment.objects.select_for_update()
        .select_related("service", "staff", "client")
        .get(pk=appointment_id)
    )
    if appointment.status not in (AppointmentStatus.BOOKED, AppointmentStatus.CONFIRMED):
        raise TransitionNotAllowed(
            "invalid_transition",
            f"A {appointment.get_status_display().lower()} appointment can't be moved.",
        )
    if by_client:
        _enforce_cutoff(appointment, now=now, salon=salon, verb="moved")
    elif actor is None or not actor.is_front_desk:
        raise NotPermitted("forbidden", "Only the front desk can move appointments.")

    target = staff or appointment.staff
    # Lock both stylists in a stable order so two opposite moves can't deadlock.
    ids = sorted({appointment.staff_id, target.pk})
    locked = {u.pk: u for u in User.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    target = locked[target.pk]
    ends_at, blocked_until = check_slot(
        staff=target,
        service=appointment.service,
        start=start,
        now=now,
        online=by_client,
        salon=salon,
        exclude_appointment_id=appointment.pk,
    )
    before = f"{fmt_local(appointment.starts_at, salon)} with {appointment.staff}"
    old_status = appointment.status
    appointment.staff = target
    appointment.starts_at = start
    appointment.ends_at = ends_at
    appointment.blocked_until = blocked_until
    if by_client and appointment.status == AppointmentStatus.CONFIRMED:
        appointment.status = AppointmentStatus.BOOKED
        appointment.status_changed_at = now
    try:
        with transaction.atomic():
            appointment.save()
    except IntegrityError as error:
        if is_exclusion_violation(error):
            raise SlotUnavailable(
                "overlap", f"{target} already has an appointment then."
            ) from error
        raise
    record_event(
        appointment,
        "rescheduled",
        at=now,
        actor=actor,
        by_client=by_client,
        from_status=old_status,
        to_status=appointment.status,
        detail=f"{before} → {fmt_local(start, salon)} with {target}",
    )
    return appointment


def _enforce_cutoff(
    appointment: Appointment, *, now: datetime, salon: SalonSettings, verb: str
) -> None:
    cutoff = appointment.starts_at - timedelta(hours=salon.cancel_cutoff_hours)
    if now >= cutoff:
        raise TransitionNotAllowed(
            "past_cutoff",
            f"Appointments can be {verb} online until {salon.cancel_cutoff_hours} hours "
            "before the start. Please call the salon.",
        )
