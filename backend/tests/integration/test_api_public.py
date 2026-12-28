"""The no-account booking flow."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from salon.models import Appointment, AppointmentStatus, Client
from tests.conftest import at

pytestmark = pytest.mark.django_db

THURSDAY = "2027-01-14"


def payload(cut: Any, **kw: Any) -> dict[str, Any]:
    return {
        "service": cut.pk,
        "starts_at": f"{THURSDAY}T10:00:00Z",
        "first_name": "Pat",
        "last_name": "Public",
        "email": "pat@example.com",
        "phone": "07700 900456",
        **kw,
    }


def test_public_salon_hides_private_things(frozen: Any, anon: Any, skills: None, desk: Any) -> None:
    body = anon.get("/api/v1/public/salon").json()
    assert [s["name"] for s in body["services"]] == ["Cut"]  # colour is in-person only
    assert {s["display_name"] for s in body["staff"]} == {"Ana Stylist", "Ben Barber"}
    assert "email" not in body["staff"][0]


def test_book_view_and_cancel_with_the_private_link(
    frozen: Any, anon: Any, skills: None, cut: Any
) -> None:
    slots = anon.get(f"/api/v1/public/availability?service={cut.pk}&date={THURSDAY}").json()
    assert slots[0]["start"] == f"{THURSDAY}T09:00:00Z"
    res = anon.post("/api/v1/public/bookings", payload(cut, note="Short please"), format="json")
    assert res.status_code == 201
    token = res.json()["manage_token"]
    appt = Appointment.objects.get(manage_token=token)
    assert (appt.source, appt.client_note, appt.client.email) == (
        "online",
        "Short please",
        "pat@example.com",
    )
    view = anon.get(f"/api/v1/public/bookings/{token}").json()
    assert (view["status"], view["can_change"], view["client_first_name"]) == (
        "booked",
        True,
        "Pat",
    )
    cancelled = anon.post(f"/api/v1/public/bookings/{token}/cancel").json()
    assert (cancelled["status"], cancelled["can_change"]) == ("cancelled", False)
    assert anon.get("/api/v1/public/bookings/not-a-token").status_code == 404


def test_public_reschedule(frozen: Any, anon: Any, skills: None, cut: Any, ben: Any) -> None:
    token = anon.post("/api/v1/public/bookings", payload(cut), format="json").json()["manage_token"]
    res = anon.post(
        f"/api/v1/public/bookings/{token}/reschedule",
        {"starts_at": f"{THURSDAY}T14:00:00Z", "staff": ben.pk},
        format="json",
    )
    assert res.status_code == 200
    assert (res.json()["staff_name"], res.json()["starts_at"]) == (
        "Ben Barber",
        f"{THURSDAY}T14:00:00Z",
    )


def test_public_rules(frozen: Any, anon: Any, skills: None, cut: Any, colour: Any) -> None:
    soon = anon.post(
        "/api/v1/public/bookings", payload(cut, starts_at="2027-01-11T09:00:00Z"), format="json"
    )
    assert soon.json()["error"]["code"] == "too_soon"
    offline = anon.post("/api/v1/public/bookings", payload(cut, service=colour.pk), format="json")
    assert offline.status_code == 400
    assert anon.get(f"/api/v1/public/availability?service={colour.pk}&date={THURSDAY}").json() == []
    first = anon.post("/api/v1/public/bookings", payload(cut), format="json")
    assert first.status_code == 201
    taken = anon.post(
        "/api/v1/public/bookings",
        payload(cut, email="other@example.com", staff=first.json()["staff"]),
        format="json",
    )
    assert taken.json()["error"]["code"] == "overlap"
    assert Client.objects.filter(email="other@example.com").exists()  # remembered for the desk


def test_public_cancel_after_cutoff_needs_a_call(
    frozen: Any, anon: Any, skills: None, cut: Any
) -> None:
    token = anon.post("/api/v1/public/bookings", payload(cut), format="json").json()["manage_token"]
    frozen(at(date(2027, 1, 13), 11))
    view = anon.get(f"/api/v1/public/bookings/{token}").json()
    assert view["can_change"] is False
    res = anon.post(f"/api/v1/public/bookings/{token}/cancel")
    assert (res.status_code, res.json()["error"]["code"]) == (409, "past_cutoff")
    assert Appointment.objects.get(manage_token=token).status == AppointmentStatus.BOOKED


def test_public_booking_ignores_a_staff_session(
    frozen: Any, as_desk: Any, skills: None, cut: Any
) -> None:
    res = as_desk.post("/api/v1/public/bookings", payload(cut), format="json")
    appt = Appointment.objects.get(manage_token=res.json()["manage_token"])
    assert appt.created_by is None
    assert appt.events.first().actor_label == "Client (online)"


def test_public_booking_is_throttled(frozen: Any, anon: Any, skills: None, cut: Any) -> None:
    codes = [anon.post("/api/v1/public/bookings", {}, format="json").status_code for _ in range(31)]
    assert codes[-1] == 429
