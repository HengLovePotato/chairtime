from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from salon.models import AppointmentStatus as S
from salon.services import lifecycle
from salon.services.errors import DomainError, NotPermitted, SlotUnavailable, TransitionNotAllowed
from tests.conftest import MONDAY, NOW, at

pytestmark = pytest.mark.django_db

START = at(MONDAY, 10)


def run(appt: Any, action: str, actor: Any, now: Any = None, **kw: Any) -> Any:
    return lifecycle.transition(appt.pk, action, now=now or START, actor=actor, **kw)


def test_happy_path_records_every_step(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    run(appt, "confirm", desk, now=NOW)
    run(appt, "check_in", ana, now=START - timedelta(minutes=5))
    run(appt, "start", ana)
    done = run(appt, "complete", ana, now=START + timedelta(minutes=40))
    assert done.status == S.COMPLETED
    assert done.status_changed_at == START + timedelta(minutes=40)
    kinds = list(done.events.values_list("kind", "from_status", "to_status", "actor_label"))
    assert kinds == [
        ("booked", "", "booked", "System"),
        ("confirm", "booked", "confirmed", "Rita Reception"),
        ("check_in", "confirmed", "checked_in", "Ana Stylist"),
        ("start", "checked_in", "in_service", "Ana Stylist"),
        ("complete", "in_service", "completed", "Ana Stylist"),
    ]


def test_complete_straight_from_checked_in(book: Any, ana: Any) -> None:
    appt = book(ana, START)
    run(appt, "check_in", ana, now=START)
    assert run(appt, "complete", ana, now=START + timedelta(minutes=30)).status == S.COMPLETED


def test_invalid_transition_names_current_status(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    with pytest.raises(TransitionNotAllowed, match="that is booked"):
        run(appt, "start", desk)


def test_unknown_action(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    with pytest.raises(DomainError) as raised:
        run(appt, "teleport", desk)
    assert raised.value.http_status == 400


def test_stylist_cannot_cancel_or_touch_others(book: Any, ana: Any, ben: Any) -> None:
    appt = book(ana, START)
    with pytest.raises(NotPermitted):
        run(appt, "cancel", ana, now=NOW)
    with pytest.raises(NotPermitted):
        run(appt, "check_in", ben)


def test_cancel_early_vs_late(book: Any, ana: Any, desk: Any) -> None:
    early = book(ana, at(MONDAY + timedelta(days=2), 10))
    done = run(early, "cancel", desk, now=NOW, reason="Moving house")
    assert (done.status, done.late_cancellation, done.cancel_reason) == (
        S.CANCELLED,
        False,
        "Moving house",
    )
    late = book(ana, START)
    done = run(late, "cancel", desk, now=NOW, reason="Ill")
    assert done.late_cancellation is True
    assert done.events.last().detail == "Ill (late cancellation)"


def test_after_start_cancel_is_refused_and_no_show_allowed(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    with pytest.raises(TransitionNotAllowed, match="no-show"):
        run(appt, "cancel", desk, now=START + timedelta(minutes=1))
    with pytest.raises(TransitionNotAllowed):
        run(appt, "no_show", desk, now=START - timedelta(minutes=1))
    assert run(appt, "no_show", desk, now=START + timedelta(minutes=10)).status == S.NO_SHOW


def test_client_can_cancel_before_cutoff_only(book: Any, ana: Any) -> None:
    later = book(ana, at(MONDAY + timedelta(days=3), 10))
    done = lifecycle.transition(later.pk, "cancel", now=NOW, by_client=True)
    assert done.status == S.CANCELLED
    assert done.events.last().actor_label == "Client (online)"
    soon = book(ana, START)
    with pytest.raises(TransitionNotAllowed) as raised:
        lifecycle.transition(soon.pk, "cancel", now=NOW, by_client=True)
    assert raised.value.code == "past_cutoff"
    with pytest.raises(NotPermitted):
        lifecycle.transition(soon.pk, "confirm", now=NOW, by_client=True)


def test_reinstate_restores_a_free_future_slot(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    run(appt, "cancel", desk, now=NOW)
    back = run(appt, "reinstate", desk, now=NOW + timedelta(minutes=5))
    assert (back.status, back.late_cancellation, back.cancel_reason) == (S.BOOKED, False, "")


def test_reinstate_refuses_when_slot_was_rebooked(
    book: Any, ana: Any, desk: Any, client_rec: Any
) -> None:
    appt = book(ana, START)
    run(appt, "cancel", desk, now=NOW)
    book(ana, START + timedelta(minutes=15))
    with pytest.raises(SlotUnavailable) as raised:
        run(appt, "reinstate", desk, now=NOW)
    assert raised.value.code == "overlap"


def test_reinstate_refuses_past_appointments(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, START)
    run(appt, "no_show", desk, now=START + timedelta(minutes=15))
    with pytest.raises(TransitionNotAllowed, match="future"):
        run(appt, "reinstate", desk, now=START + timedelta(minutes=20))
