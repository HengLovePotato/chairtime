"""State machine rules on unsaved objects: no database."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from accounts.models import Role, User
from salon.models import Appointment, AppointmentStatus
from salon.services.lifecycle import (
    ACTIONS,
    CHECK_IN_EARLY,
    available_actions,
    clock_problem,
    permitted,
)

pytestmark = pytest.mark.unit

START = datetime(2027, 1, 11, 10, 0, tzinfo=UTC)


def appt(status: str = AppointmentStatus.BOOKED, staff_id: int = 7) -> Appointment:
    a = Appointment(starts_at=START, ends_at=START + timedelta(hours=1), status=status)
    a.staff_id = staff_id
    return a


def user(role: str, pk: int = 7) -> User:
    u = User(role=role, display_name=role)
    u.pk = pk
    return u


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (AppointmentStatus.BOOKED, {"confirm", "check_in", "cancel", "no_show"}),
        (AppointmentStatus.CONFIRMED, {"check_in", "cancel", "no_show"}),
        (AppointmentStatus.CHECKED_IN, {"start", "complete"}),
        (AppointmentStatus.IN_SERVICE, {"complete"}),
        (AppointmentStatus.COMPLETED, set()),
        (AppointmentStatus.CANCELLED, {"reinstate"}),
        (AppointmentStatus.NO_SHOW, {"reinstate"}),
    ],
)
def test_transition_table(status: str, expected: set[str]) -> None:
    assert {name for name, a in ACTIONS.items() if status in a.sources} == expected


def test_every_target_is_a_real_status() -> None:
    assert {a.target for a in ACTIONS.values()} <= set(AppointmentStatus.values)


@pytest.mark.parametrize(
    ("action", "now_offset", "blocked"),
    [
        ("check_in", -CHECK_IN_EARLY - timedelta(minutes=1), True),
        ("check_in", -CHECK_IN_EARLY, False),
        ("complete", -timedelta(minutes=1), True),
        ("complete", timedelta(0), False),
        ("no_show", -timedelta(minutes=1), True),
        ("no_show", timedelta(0), False),
        ("cancel", -timedelta(minutes=1), False),
        ("cancel", timedelta(0), True),
        ("reinstate", -timedelta(minutes=1), False),
        ("reinstate", timedelta(0), True),
        ("confirm", timedelta(0), True),
        ("start", -timedelta(hours=5), False),
    ],
)
def test_clock_rules(action: str, now_offset: timedelta, blocked: bool) -> None:
    problem = clock_problem(ACTIONS[action], appt(), START + now_offset)
    assert (problem is not None) is blocked


def test_front_desk_may_do_everything() -> None:
    for role in (Role.OWNER, Role.RECEPTION):
        assert all(permitted(user(role, pk=99), appt(), a) for a in ACTIONS.values())


def test_stylist_runs_only_their_own_chair() -> None:
    mine, theirs = appt(staff_id=7), appt(staff_id=8)
    stylist = user(Role.STYLIST, pk=7)
    assert permitted(stylist, mine, ACTIONS["check_in"])
    assert permitted(stylist, mine, ACTIONS["complete"])
    assert not permitted(stylist, mine, ACTIONS["cancel"])
    assert not permitted(stylist, mine, ACTIONS["no_show"])
    assert not permitted(stylist, theirs, ACTIONS["check_in"])


def test_available_actions_combine_status_role_and_clock() -> None:
    names = [
        a.name
        for a in available_actions(appt(), user(Role.RECEPTION, 99), START - timedelta(hours=3))
    ]
    assert names == ["confirm", "cancel"]
    names = [
        a.name
        for a in available_actions(appt(), user(Role.STYLIST, 7), START + timedelta(minutes=5))
    ]
    assert names == ["check_in"]
