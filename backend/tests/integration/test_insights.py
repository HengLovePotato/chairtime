from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from salon.models import AppointmentStatus as S
from salon.models import Client, TimeOff
from salon.services import insights
from tests.conftest import MONDAY, NOW, at

pytestmark = pytest.mark.django_db


def set_status(appt: Any, status: str, **extra: Any) -> Any:
    appt.status = status
    for k, v in extra.items():
        setattr(appt, k, v)
    appt.save()
    return appt


def test_day_sheet_positions_blocks_and_counts_booked_minutes(
    salon: Any, book: Any, ana: Any, ben: Any
) -> None:
    book(ana, at(MONDAY, 10))
    cancelled = set_status(book(ben, at(MONDAY, 11)), S.CANCELLED)
    TimeOff.objects.create(
        staff=ben, starts_at=at(MONDAY, 14), ends_at=at(MONDAY, 15), reason="Dentist"
    )
    sheet = insights.day_sheet(MONDAY, salon, [ana, ben])
    assert sheet.grid_start == at(MONDAY, 9)
    assert sheet.grid_end == at(MONDAY, 18)
    assert sheet.hours[0] == (0, "09:00")
    ana_col, ben_col = sheet.columns
    (appt_block,) = [b for b in ana_col.blocks if b.kind == "appointment"]
    assert (appt_block.top, appt_block.height) == (60, 45)
    assert [(b.top, b.height) for b in ana_col.blocks if b.kind == "closed"] == [(240, 60)]
    assert ana_col.booked_minutes == 45
    assert ana_col.working_minutes == 480
    assert ana_col.utilisation == 9
    assert [b.label for b in ben_col.blocks if b.kind == "off"] == ["Dentist"]
    assert [b.kind for b in ben_col.blocks].count("appointment") == 0
    assert sheet.inactive == [cancelled]


def test_day_sheet_grows_to_fit_out_of_hours_appointments(
    salon: Any, book: Any, ana: Any, desk: Any
) -> None:
    from salon.services import booking

    appt = book(ana, at(MONDAY, 17))
    booking.reschedule(appt.pk, start=at(MONDAY, 17, 15), now=NOW, actor=desk)
    sheet = insights.day_sheet(MONDAY, salon, [ana])
    assert sheet.grid_end == at(MONDAY, 19)  # 17:15 + 45 + 15 buffer -> 18:15, rounded up


def test_due_back_lists_clients_past_their_interval_without_a_booking(
    salon: Any, book: Any, ana: Any, cut: Any
) -> None:
    today = MONDAY
    old = book(ana, at(today - timedelta(days=45), 10), now=at(today - timedelta(days=50), 8))
    set_status(old, S.COMPLETED)
    rows = insights.due_back(today=today, salon=salon, now=NOW)
    assert [(r.client.first_name, r.service_name, r.days_overdue(today)) for r in rows] == [
        ("Chris", "Cut", 3)
    ]


def test_due_back_skips_booked_recent_and_lapsed(salon: Any, book: Any, ana: Any) -> None:
    def visit(client: Any, days_ago: int) -> None:
        appt = book(
            ana,
            at(MONDAY - timedelta(days=days_ago), 10),
            client=client,
            now=at(MONDAY - timedelta(days=200), 8),
        )
        set_status(appt, S.COMPLETED)

    booked = Client.objects.create(first_name="Booked", phone="1")
    visit(booked, 49)
    book(ana, at(MONDAY + timedelta(days=3), 10), client=booked)
    recent = Client.objects.create(first_name="Recent", phone="2")
    visit(recent, 21)
    lapsed = Client.objects.create(first_name="Lapsed", phone="3")
    visit(lapsed, 119)
    soon = Client.objects.create(first_name="Soon", phone="4")
    visit(soon, 35)  # due in 7 days, the edge of the window
    names = [r.client.first_name for r in insights.due_back(today=MONDAY, salon=salon, now=NOW)]
    assert names == ["Soon"]


def test_due_back_uses_latest_visit_per_service(salon: Any, book: Any, ana: Any) -> None:
    for days_ago in (90, 46):
        appt = book(
            ana, at(MONDAY - timedelta(days=days_ago), 10), now=at(MONDAY - timedelta(days=200), 8)
        )
        set_status(appt, S.COMPLETED)
    (row,) = insights.due_back(today=MONDAY, salon=salon, now=NOW)
    assert row.last_visit == MONDAY - timedelta(days=46)


def test_team_report_counts_outcomes_and_net_hours(
    salon: Any, book: Any, ana: Any, ben: Any
) -> None:
    week_ago = MONDAY - timedelta(days=7)
    early = at(week_ago - timedelta(days=10), 8)
    set_status(book(ana, at(week_ago, 10), now=early), S.COMPLETED)
    set_status(book(ana, at(week_ago, 11), now=early), S.NO_SHOW)
    set_status(book(ben, at(week_ago, 12), now=early), S.CANCELLED, late_cancellation=True)
    TimeOff.objects.create(staff=ben, starts_at=at(week_ago, 10), ends_at=at(week_ago, 12))
    report = insights.team_report(week_ago, week_ago, salon, [ana, ben])
    a, b = report.rows
    assert (a.working_minutes, a.booked_minutes, a.completed, a.no_shows) == (480, 45, 1, 1)
    assert a.revenue == Decimal("40.00")
    assert a.no_show_rate == 50
    assert (b.working_minutes, b.cancellations, b.late_cancellations) == (240, 1, 1)
    assert report.services == [("Cut", 1, Decimal("40.00"))]
    assert report.totals.working_minutes == 720
