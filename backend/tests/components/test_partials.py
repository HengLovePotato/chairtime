"""Server-rendered components: render templates with a context and inspect the HTML."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from bs4 import BeautifulSoup
from django.template import Context, Template
from django.template.loader import render_to_string
from django.test import RequestFactory

from salon.models import AppointmentStatus
from salon.services import insights, lifecycle
from salon.services.availability import find_slots
from salon.web.desk import group_slots
from tests.conftest import MONDAY, NOW, at

pytestmark = pytest.mark.django_db


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def render(template: str, request_user: Any = None, **context: Any) -> BeautifulSoup:
    request = RequestFactory().get("/")
    if request_user is not None:
        request.user = request_user
    return soup(render_to_string(template, context, request=request))


@pytest.mark.parametrize("status", [s.value for s in AppointmentStatus])
def test_status_badge_has_label_and_colour_class(status: str) -> None:
    html = Template("{% load salon_tags %}{% status_badge s %}").render(Context({"s": status}))
    badge = soup(html).span
    assert f"status-{status}" in badge["class"]
    assert badge.text == AppointmentStatus(status).label


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("{{ 75|minutes }}", "1 h 15 min"),
        ("{{ 60|minutes }}", "1 h"),
        ("{{ 45|minutes }}", "45 min"),
        ("{{ 90|hours }}", "1.5 h"),
        ("{{ 120|hours }}", "2 h"),
        ("{{ 0|hours }}", "0 h"),
    ],
)
def test_duration_filters(expr: str, expected: str) -> None:
    assert Template("{% load salon_tags %}" + expr).render(Context()) == expected


def test_money_uses_salon_currency(salon: Any) -> None:
    html = Template("{% load salon_tags %}{{ v|money:salon }}").render(
        Context({"v": "1234.5", "salon": salon})
    )
    assert html == "GBP 1,234.50"


def test_slots_group_by_part_of_day_and_carry_staff(
    salon: Any, skills: None, cut: Any, ana: Any, ben: Any
) -> None:
    slots = find_slots(cut, MONDAY, now=NOW)
    groups = group_slots(slots, salon.tz)
    assert [name for name, _ in groups] == ["Morning", "Afternoon", "Evening"]
    names = {ana.pk: "Ana Stylist", ben.pk: "Ben Barber"}
    page = render(
        "salon/partials/slots.html",
        service=cut,
        member=None,
        day=MONDAY,
        groups=groups,
        names=names,
        online=False,
        selected="",
        pin_staff=False,
    )
    radios = page.select("input[name=slot]")
    assert len(radios) == len(slots)
    first = radios[0]
    assert first["value"] == f"{slots[0].start.isoformat()}|"  # anyone: decided at booking time
    assert first["data-label"].startswith("Mon 11 Jan · 09:00")
    assert "1 free" in page.text
    assert "2 free" in page.text


def test_slots_pin_a_stylist_when_moving(
    salon: Any, skills: None, cut: Any, ana: Any, ben: Any
) -> None:
    groups = group_slots(find_slots(cut, MONDAY, now=NOW), salon.tz)
    page = render(
        "salon/partials/slots.html",
        service=cut,
        member=None,
        day=MONDAY,
        groups=groups,
        names={},
        online=False,
        selected="",
        pin_staff=True,
    )
    assert all(not r["value"].endswith("|") for r in page.select("input[name=slot]"))


def test_slots_empty_states(salon: Any, cut: Any, ana: Any) -> None:
    assert "Choose a service" in render("salon/partials/slots.html", service=None, groups=[]).text
    page = render("salon/partials/slots.html", service=cut, member=ana, day=MONDAY, groups=[])
    assert "No free times on Monday 11 January with Ana Stylist" in " ".join(page.text.split())


def test_client_pick_results(client_rec: Any) -> None:
    assert (
        "at least two letters" in render("salon/partials/client_pick.html", q="c", results=[]).text
    )
    assert "No client matches" in render("salon/partials/client_pick.html", q="zz", results=[]).text
    page = render("salon/partials/client_pick.html", q="chr", results=[client_rec])
    radio = page.select_one("input[name=client]")
    assert radio["value"] == str(client_rec.pk)
    assert "Chris Client" in page.text


def test_panel_shows_only_allowed_actions(salon: Any, book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    for user, expected in ((desk, {"confirm", "check_in", "cancel"}), (ana, {"check_in"})):
        actions = lifecycle.available_actions(appt, user, at(MONDAY, 9, 30))
        page = render(
            "salon/appointments/_panel.html",
            request_user=user,
            appointment=appt,
            actions=actions,
            events=appt.events.all(),
            standing=None,
            can_move=user.is_front_desk,
            salon=salon,
        )
        assert {b["data-action"] for b in page.select("[data-action]")} == expected
        assert bool(page.find("a", string="Move")) is user.is_front_desk


def test_day_sheet_renders_columns_blocks_and_inactive(
    salon: Any, book: Any, ana: Any, ben: Any, owner: Any
) -> None:
    book(ana, at(MONDAY, 10))
    gone = book(ben, at(MONDAY, 12))
    gone.status = AppointmentStatus.CANCELLED
    gone.save()
    sheet = insights.day_sheet(MONDAY, salon, [ana, ben])
    page = render(
        "salon/day/_sheet.html",
        request_user=owner,
        sheet=sheet,
        day=MONDAY,
        stats={"count": 1, "booked": 45, "utilisation": 5, "takings": 40, "waiting": 0},
        salon=salon,
    )
    grid = page.select_one("[data-day-grid]")
    assert grid["data-grid-minutes"] == "540"
    assert [c["data-column"] for c in page.select("[data-column]")] == [str(ana.pk), str(ben.pk)]
    block = page.select_one("[data-appointment]")
    assert "--top: 60" in block["style"]
    assert "Chris Client" in block.text
    assert "Cancelled" in page.text  # listed under cancelled & no-shows
    assert page.select_one("#day")["hx-trigger"] == "day-changed from:body, every 60s"


def test_due_back_badges(salon: Any, desk: Any, client_rec: Any) -> None:
    row = insights.DueBack(
        client_rec, "Cut", MONDAY - timedelta(days=50), MONDAY - timedelta(days=8), "Ana"
    )
    soon = insights.DueBack(
        client_rec, "Cut", MONDAY - timedelta(days=40), MONDAY + timedelta(days=2), "Ana"
    )
    page = render(
        "salon/due_back.html",
        request_user=desk,
        today=MONDAY,
        salon=salon,
        rows=[
            {"row": row, "overdue": 8, "due_in": -8, "service_id": 1, "staff_id": 2},
            {"row": soon, "overdue": -2, "due_in": 2, "service_id": "", "staff_id": ""},
        ],
    )
    text = " ".join(page.text.split())
    assert "8 days over" in text
    assert "in 2 days" in text
    assert page.select_one("a.btn-secondary")["href"].endswith(
        f"client={client_rec.pk}&service=1&staff=2"
    )
