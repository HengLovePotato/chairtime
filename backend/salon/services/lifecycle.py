"""The appointment state machine.

::

    booked ──confirm──▶ confirmed
      │  ╲                 │
      │   ╲──check_in──────┤──check_in──▶ checked_in ──start──▶ in_service
      │                    │                   │                    │
      │                    │                   └──────complete──────┴──▶ completed
      ├──cancel / no_show──┴──cancel / no_show──▶ cancelled | no_show
      ◀───────────────────reinstate (future only, slot still free)───────┘

Each action has allowed source statuses, a clock rule and a role rule. Stylists can run
their own chair (check in, start, complete); the front desk (owner, reception) can do
everything; clients can cancel through their private link until the cut-off.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction

from accounts.models import User

from ..models import Appointment, AppointmentStatus, SalonSettings
from .availability import check_slot
from .booking import _enforce_cutoff, fmt_local, is_exclusion_violation, record_event
from .errors import DomainError, NotPermitted, SlotUnavailable, TransitionNotAllowed

S = AppointmentStatus
CHECK_IN_EARLY = timedelta(hours=2)


@dataclass(frozen=True)
class Action:
    name: str
    label: str
    sources: frozenset[str]
    target: str
    stylist_allowed: bool = False
    tone: str = "neutral"


ACTIONS: dict[str, Action] = {
    a.name: a
    for a in (
        Action("confirm", "Confirm", frozenset({S.BOOKED}), S.CONFIRMED),
        Action(
            "check_in",
            "Check in",
            frozenset({S.BOOKED, S.CONFIRMED}),
            S.CHECKED_IN,
            stylist_allowed=True,
            tone="primary",
        ),
        Action("start", "Start service", frozenset({S.CHECKED_IN}), S.IN_SERVICE, True, "primary"),
        Action(
            "complete",
            "Complete",
            frozenset({S.CHECKED_IN, S.IN_SERVICE}),
            S.COMPLETED,
            True,
            "success",
        ),
        Action("cancel", "Cancel", frozenset({S.BOOKED, S.CONFIRMED}), S.CANCELLED, tone="danger"),
        Action(
            "no_show", "Mark no-show", frozenset({S.BOOKED, S.CONFIRMED}), S.NO_SHOW, tone="danger"
        ),
        Action("reinstate", "Reinstate", frozenset({S.CANCELLED, S.NO_SHOW}), S.BOOKED),
    )
}


def clock_problem(action: Action, appointment: Appointment, now: datetime) -> str | None:
    """Why the clock forbids ``action`` right now, or None if it's fine."""
    starts = appointment.starts_at
    if action.name == "confirm" and now >= starts:
        return "This appointment has already started."
    if action.name == "check_in" and now < starts - CHECK_IN_EARLY:
        return "Check-in opens two hours before the appointment."
    if action.name == "complete" and now < starts:
        return "An appointment can't be completed before it starts."
    if action.name == "no_show" and now < starts:
        return "A client can only be marked as a no-show once the start time has passed."
    if action.name == "cancel" and now >= starts:
        return "The appointment time has passed; mark it as a no-show instead."
    if action.name == "reinstate" and now >= starts:
        return "Only appointments that are still in the future can be reinstated."
    return None


def permitted(user: User, appointment: Appointment, action: Action) -> bool:
    if user.is_front_desk:
        return True
    return action.stylist_allowed and appointment.staff_id == user.pk


def available_actions(appointment: Appointment, user: User, now: datetime) -> list[Action]:
    """Actions to offer in the UI: valid from this status, allowed for this user and not
    blocked by the clock."""
    return [
        a
        for a in ACTIONS.values()
        if appointment.status in a.sources
        and permitted(user, appointment, a)
        and clock_problem(a, appointment, now) is None
    ]


@transaction.atomic
def transition(
    appointment_id: int,
    action_name: str,
    *,
    now: datetime,
    actor: User | None = None,
    reason: str = "",
    by_client: bool = False,
) -> Appointment:
    action = ACTIONS.get(action_name)
    if action is None:
        raise DomainError("unknown_action", f"Unknown action {action_name!r}.", http_status=400)
    salon = SalonSettings.load()
    appointment = (
        Appointment.objects.select_for_update()
        .select_related("service", "staff", "client")
        .get(pk=appointment_id)
    )

    if by_client:
        if action.name != "cancel":
            raise NotPermitted("forbidden", "Clients can only cancel their own appointments.")
    elif actor is None or not permitted(actor, appointment, action):
        raise NotPermitted("forbidden", f"You can't {action.label.lower()} this appointment.")

    if appointment.status not in action.sources:
        raise TransitionNotAllowed(
            "invalid_transition",
            f"Can't {action.label.lower()} an appointment that is "
            f"{appointment.get_status_display().lower()}.",
        )
    problem = clock_problem(action, appointment, now)
    if problem:
        raise TransitionNotAllowed("too_early_or_late", problem)
    if by_client:
        _enforce_cutoff(appointment, now=now, salon=salon, verb="cancelled")

    old_status = appointment.status
    detail = reason.strip()
    if action.name == "cancel":
        cutoff = appointment.starts_at - timedelta(hours=salon.cancel_cutoff_hours)
        appointment.late_cancellation = now >= cutoff
        appointment.cancel_reason = detail[:200]
        if appointment.late_cancellation:
            detail = (detail + " (late cancellation)").strip()
    elif action.name == "reinstate":
        User.objects.select_for_update().filter(pk=appointment.staff_id).first()
        check_slot(
            staff=appointment.staff,
            service=appointment.service,
            start=appointment.starts_at,
            now=now,
            online=False,
            salon=salon,
            exclude_appointment_id=appointment.pk,
            enforce_notice=False,
        )
        appointment.late_cancellation = False
        appointment.cancel_reason = ""
        detail = detail or f"Back on for {fmt_local(appointment.starts_at, salon)}"

    appointment.status = action.target
    appointment.status_changed_at = now
    try:
        with transaction.atomic():
            appointment.save()
    except IntegrityError as error:
        if is_exclusion_violation(error):
            raise SlotUnavailable(
                "overlap", "Someone else has been booked into that time since."
            ) from error
        raise
    record_event(
        appointment,
        action.name,
        at=now,
        actor=actor,
        by_client=by_client,
        from_status=old_status,
        to_status=appointment.status,
        detail=detail,
    )
    return appointment
