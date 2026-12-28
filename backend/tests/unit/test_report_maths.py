from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from accounts.models import User
from salon.models import Client
from salon.services.insights import DueBack, Report, StaffReport

pytestmark = pytest.mark.unit


def test_utilisation_and_no_show_rate_round_and_handle_zero() -> None:
    row = StaffReport(
        User(display_name="A"), working_minutes=480, booked_minutes=300, completed=9, no_shows=1
    )
    assert row.utilisation == 62
    assert row.no_show_rate == 10
    empty = StaffReport(User(display_name="B"))
    assert empty.utilisation == 0
    assert empty.no_show_rate == 0


def test_totals_add_up_every_column() -> None:
    a = StaffReport(User(display_name="A"), 100, 50, 2, 1, 1, 1, Decimal("80"))
    b = StaffReport(User(display_name="B"), 300, 150, 3, 0, 2, 0, Decimal("120.50"))
    total = Report(date(2027, 1, 1), date(2027, 1, 7), [a, b], []).totals
    assert (total.working_minutes, total.booked_minutes, total.completed) == (400, 200, 5)
    assert (total.no_shows, total.cancellations, total.late_cancellations) == (1, 3, 1)
    assert total.revenue == Decimal("200.50")
    assert total.utilisation == 50


def test_days_overdue_is_negative_before_due_date() -> None:
    row = DueBack(Client(first_name="X"), "Cut", date(2027, 1, 1), date(2027, 2, 12), "Ana")
    assert row.days_overdue(date(2027, 2, 10)) == -2
    assert row.days_overdue(date(2027, 2, 15)) == 3
