"""The htmx web UI end to end through Django's test client."""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest
from django.test import Client as WebClient

from salon.models import Appointment, AppointmentStatus, Client, Service, WorkingHours
from tests.conftest import MONDAY, PASSWORD, at

pytestmark = pytest.mark.django_db

HX = {"HTTP_HX_REQUEST": "true"}


def web(user: Any = None) -> WebClient:
    c = WebClient()
    if user is not None:
        c.force_login(user)
    return c


def test_login_flow_and_redirects(frozen: Any, owner: Any) -> None:
    c = WebClient()
    res = c.get("/")
    assert res.status_code == 302
    assert res["Location"].startswith("/login/")
    bad = c.post("/login/", {"username": "owner@test.dev", "password": "wrong"})
    assert "Email or password is wrong." in bad.content.decode()
    ok = c.post("/login/", {"username": "OWNER@test.dev", "password": PASSWORD})
    assert ok.status_code == 302
    assert c.get("/").status_code == 200
    assert c.post("/logout/").status_code == 302
    assert c.get("/").status_code == 302


def test_login_attempts_are_limited(salon: Any, owner: Any) -> None:
    c = WebClient()
    for _ in range(10):
        c.post("/login/", {"username": "owner@test.dev", "password": "wrong"})
    blocked = c.post("/login/", {"username": "owner@test.dev", "password": PASSWORD})
    assert blocked.status_code == 429
    assert "Too many attempts" in blocked.content.decode()


@pytest.mark.parametrize(
    ("who", "url", "status"),
    [
        ("ana", "/", 200),
        ("ana", "/clients/", 200),
        ("ana", "/book/", 403),
        ("ana", "/due-back/", 403),
        ("desk", "/due-back/", 200),
        ("desk", "/team/", 403),
        ("desk", "/reports/", 403),
        ("owner", "/team/", 200),
        ("owner", "/reports/", 200),
        ("owner", "/settings/", 200),
        ("owner", "/services/", 200),
    ],
)
def test_role_access(
    frozen: Any, request: pytest.FixtureRequest, skills: None, who: str, url: str, status: int
) -> None:
    user = request.getfixturevalue(who)
    assert web(user).get(url).status_code == status


def test_day_sheet_page_and_partial(frozen: Any, book: Any, ana: Any, desk: Any) -> None:
    book(ana, at(MONDAY, 10))
    page = web(desk).get("/?date=2027-01-11").content.decode()
    assert "Chris Client" in page
    assert "<html" in page
    partial = web(desk).get("/?date=2027-01-11", **HX).content.decode()
    assert partial.lstrip().startswith('<div id="day"')
    assert "Chris Client" in partial
    assert "Chris Client" not in web(desk).get("/?date=2027-01-12").content.decode()


def test_panel_action_returns_panel_toast_and_refresh(
    frozen: Any, book: Any, ana: Any, desk: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    panel = web(desk).get(f"/appointments/{appt.pk}/", **HX)
    assert 'data-action="confirm"' in panel.content.decode()
    res = web(desk).post(f"/appointments/{appt.pk}/act/confirm/", **HX)
    assert res.status_code == 200
    events = json.loads(res["HX-Trigger"])
    assert events["day-changed"] is True
    assert events["toast"]["message"] == "Confirm: Chris Client · Cut"
    appt.refresh_from_db()
    assert appt.status == AppointmentStatus.CONFIRMED


def test_panel_action_error_is_shown_not_raised(
    frozen: Any, book: Any, ana: Any, desk: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    res = web(desk).post(f"/appointments/{appt.pk}/act/start/", **HX)
    assert res.status_code == 200
    assert json.loads(res["HX-Trigger"])["toast"]["level"] == "error"
    assert 'role="alert"' in res.content.decode()


def test_non_htmx_action_redirects_with_message(
    frozen: Any, book: Any, ana: Any, desk: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    res = web(desk).post(f"/appointments/{appt.pk}/act/cancel/", {"reason": "Ill"})
    assert res.status_code == 302
    appt.refresh_from_db()
    assert (appt.status, appt.cancel_reason, appt.late_cancellation) == ("cancelled", "Ill", True)


def test_stylist_cannot_post_desk_actions(frozen: Any, book: Any, ana: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    res = web(ana).post(f"/appointments/{appt.pk}/act/cancel/", **HX)
    assert json.loads(res["HX-Trigger"])["toast"]["message"] == "You can't cancel this appointment."
    appt.refresh_from_db()
    assert appt.status == AppointmentStatus.BOOKED


def test_booking_form_slots_and_submit(
    frozen: Any, skills: None, desk: Any, cut: Any, ana: Any, client_rec: Any
) -> None:
    c = web(desk)
    slots = c.get(f"/book/slots/?service={cut.pk}&staff={ana.pk}&date=2027-01-11").content.decode()
    assert 'value="2027-01-11T09:00:00+00:00|' in slots
    res = c.post(
        "/book/",
        {
            "service": cut.pk,
            "client": client_rec.pk,
            "slot": f"2027-01-11T09:00:00+00:00|{ana.pk}",
            "notes": "Fringe only",
        },
    )
    assert res.status_code == 302
    appt = Appointment.objects.get()
    assert (appt.staff, appt.notes, appt.created_by) == (ana, "Fringe only", desk)
    assert res["Location"] == f"/?date=2027-01-11&open={appt.pk}"


def test_booking_form_creates_new_client_and_reports_errors(
    frozen: Any, skills: None, desk: Any, cut: Any
) -> None:
    c = web(desk)
    missing = c.post("/book/", {"service": cut.pk})
    assert missing.status_code == 422
    assert "Choose a time." in missing.content.decode()
    res = c.post(
        "/book/",
        {
            "service": cut.pk,
            "slot": "2027-01-11T11:00:00+00:00|",
            "new_first_name": "Nina",
            "new_phone": "0700",
        },
    )
    assert res.status_code == 302
    assert Appointment.objects.get().client.first_name == "Nina"
    clash = c.post(
        "/book/",
        {
            "service": cut.pk,
            "slot": "2027-01-11T09:00:00+00:00|",
            "client": Client.objects.get().pk,
        },
    )
    assert clash.status_code == 302  # Ana is free at 09:00, Ben isn't working yet
    again = c.post(
        "/book/",
        {
            "service": cut.pk,
            "slot": "2027-01-11T09:00:00+00:00|",
            "client": Client.objects.get().pk,
        },
    )
    assert again.status_code == 422
    assert "no longer available" in again.content.decode()


def test_client_pick_and_list_search(frozen: Any, desk: Any, client_rec: Any) -> None:
    assert "Chris Client" in web(desk).get("/book/clients/?q=chri").content.decode()
    table = web(desk).get("/clients/?q=client", **HX).content.decode()
    assert "Chris Client" in table
    assert "<html" not in table
    assert "No clients match" in web(desk).get("/clients/?q=nobody", **HX).content.decode()


def test_client_detail_notes_and_form(frozen: Any, desk: Any, ana: Any, client_rec: Any) -> None:
    assert "Chris Client" in web(ana).get(f"/clients/{client_rec.pk}/").content.decode()
    res = web(desk).post(f"/clients/{client_rec.pk}/notes/", {"notes": "Formula 7.1"}, **HX)
    assert json.loads(res["HX-Trigger"])["toast"]["message"] == "Notes saved."
    client_rec.refresh_from_db()
    assert client_rec.notes == "Formula 7.1"
    assert web(ana).post(f"/clients/{client_rec.pk}/notes/", {"notes": "x"}).status_code == 403
    bad = web(desk).post("/clients/new/", {"first_name": "No contact"})
    assert "Add a phone number or an email address." in bad.content.decode()
    ok = web(desk).post("/clients/new/", {"first_name": "Lee", "phone": "0711"})
    assert ok.status_code == 302


def test_move_page(frozen: Any, book: Any, ana: Any, ben: Any, desk: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    slots = (
        web(desk)
        .get(f"/appointments/{appt.pk}/move/slots/?staff={ana.pk}&date=2027-01-11")
        .content.decode()
    )
    assert 'value="2027-01-11T10:15:00+00:00|' in slots  # overlaps its own current time
    res = web(desk).post(
        f"/appointments/{appt.pk}/move/", {"slot": f"2027-01-11T14:00:00+00:00|{ben.pk}"}
    )
    assert res.status_code == 302
    appt.refresh_from_db()
    assert (appt.staff, appt.starts_at) == (ben, at(MONDAY, 14))


def test_owner_edits_hours_skills_and_time_off(
    frozen: Any, owner: Any, ana: Any, cut: Any, book: Any
) -> None:
    c = web(owner)
    c.post(
        f"/team/{ana.pk}/hours/",
        {"d0_1_start": "10:00", "d0_1_end": "12:00", "d0_2_start": "13:00", "d0_2_end": "15:00"},
    )
    assert list(WorkingHours.objects.filter(staff=ana).values_list("weekday", flat=True)) == [0, 0]
    res = c.post(
        f"/team/{ana.pk}/hours/",
        {"d1_1_start": "10:00", "d1_1_end": "12:00", "d1_2_start": "11:00", "d1_2_end": "13:00"},
        follow=True,
    )
    assert "Tue: the two blocks overlap." in res.content.decode()
    assert WorkingHours.objects.filter(staff=ana).count() == 2  # unchanged
    c.post(f"/team/{ana.pk}/skills/", {"service": [cut.pk], f"override_{cut.pk}": "50"})
    assert ana.skills.get().duration_override == 50
    book(ana, at(MONDAY, 10))
    res = c.post(
        f"/team/{ana.pk}/time-off/",
        {"starts_at": "2027-01-11 09:00", "ends_at": "2027-01-11 12:00", "reason": "Dentist"},
        follow=True,
    )
    assert "1 booked appointment(s) fall in this time off" in res.content.decode()


def test_owner_cannot_demote_last_owner(frozen: Any, owner: Any) -> None:
    res = web(owner).post(
        f"/team/{owner.pk}/",
        {
            "display_name": "O",
            "email": "owner@test.dev",
            "role": "stylist",
            "color": "#123456",
            "is_active": "on",
        },
    )
    assert "at least one active owner" in res.content.decode()


def test_service_delete_is_blocked_when_used(
    frozen: Any, owner: Any, book: Any, ana: Any, cut: Any
) -> None:
    book(ana, at(MONDAY, 10))
    res = web(owner).post(f"/services/{cut.pk}/edit/", {"delete": "1"}, follow=True)
    assert "untick “Offered”" in res.content.decode()
    assert Service.objects.filter(pk=cut.pk).exists()


def test_settings_form_validates(frozen: Any, owner: Any, salon: Any) -> None:
    data = {
        "name": "S",
        "timezone": "Nowhere/Land",
        "currency": "E1",
        "slot_step_minutes": 15,
        "min_notice_minutes": 60,
        "booking_horizon_days": 30,
        "cancel_cutoff_hours": 24,
        "no_show_flag_threshold": 2,
    }
    page = web(owner).post("/settings/", data).content.decode()
    assert "is not a known IANA time zone" in page
    assert "three-letter ISO code" in page
    data.update(timezone="Asia/Kuala_Lumpur", currency="myr")
    assert web(owner).post("/settings/", data).status_code == 302
    salon.refresh_from_db()
    assert (salon.timezone, salon.currency) == ("Asia/Kuala_Lumpur", "MYR")


def test_reports_and_due_back_pages(frozen: Any, owner: Any, book: Any, ana: Any) -> None:
    old = book(ana, at(MONDAY - timedelta(days=42), 10), now=at(MONDAY - timedelta(days=60), 8))
    old.status = AppointmentStatus.COMPLETED
    old.save()
    assert "Chris Client" in web(owner).get("/due-back/").content.decode()
    page = web(owner).get("/reports/?from=2026-11-30&to=2026-11-30").content.decode()
    assert "GBP 40.00" in page


def test_public_booking_flow(frozen: Any, skills: None, cut: Any, ana: Any) -> None:
    c = WebClient()
    page = c.get("/book-online/").content.decode()
    assert "Cut" in page
    assert "Colour" not in page
    slots = c.get(f"/book-online/slots/?service={cut.pk}&date=2027-01-14").content.decode()
    assert "free" not in slots  # anonymous view doesn't reveal who's free
    bad = c.post(
        "/book-online/",
        {
            "service": cut.pk,
            "slot": "2027-01-14T10:00:00+00:00|",
            "first_name": "",
            "email": "nope",
            "phone": "",
        },
    )
    assert bad.status_code == 422
    body = bad.content.decode()
    assert "Tell us your first name." in body
    assert "valid email" in body
    res = c.post(
        "/book-online/",
        {
            "service": cut.pk,
            "slot": "2027-01-14T10:00:00+00:00|",
            "first_name": "Pat",
            "email": "pat@example.com",
            "phone": "0700",
        },
    )
    assert res.status_code == 302
    appt = Appointment.objects.get()
    assert res["Location"] == f"/my-booking/{appt.manage_token}/?new=1"
    manage = c.get(res["Location"]).content.decode()
    assert "You're booked, Pat!" in manage
    moved = c.post(
        f"/my-booking/{appt.manage_token}/move/", {"slot": f"2027-01-14T15:00:00+00:00|{ana.pk}"}
    )
    assert moved.status_code == 302
    c.post(f"/my-booking/{appt.manage_token}/cancel/")
    appt.refresh_from_db()
    assert (appt.status, appt.starts_at) == ("cancelled", at(date(2027, 1, 14), 15))
    assert "Book another time" in c.get(f"/my-booking/{appt.manage_token}/").content.decode()


def test_public_page_when_online_booking_is_off(frozen: Any, salon: Any) -> None:
    salon.online_booking_enabled = False
    salon.save()
    assert "Online booking is paused" in WebClient().get("/book-online/").content.decode()


def test_unknown_pages_and_ids(frozen: Any, owner: Any) -> None:
    assert web(owner).get("/appointments/999999/").status_code == 404
    assert WebClient().get("/my-booking/nope/").status_code == 404
    assert web(owner).get("/book/slots/?service=abc&date=bad").status_code == 200
    assert WebClient().get("/healthz").json() == {"status": "ok"}
