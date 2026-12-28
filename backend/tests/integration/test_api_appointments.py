from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from salon.models import AppointmentStatus as S
from tests.conftest import MONDAY, at

pytestmark = pytest.mark.django_db


def test_desk_books_and_lists_the_day(
    frozen: Any, as_desk: Any, skills: None, ana: Any, cut: Any, client_rec: Any
) -> None:
    res = as_desk.post(
        "/api/v1/appointments",
        {
            "service": cut.pk,
            "staff": ana.pk,
            "client": client_rec.pk,
            "starts_at": "2027-01-11T10:00:00Z",
            "notes": "First visit",
        },
        format="json",
    )
    assert res.status_code == 201
    body = res.json()
    assert (body["status"], body["staff_name"], body["client_name"], body["ends_at"]) == (
        "booked",
        "Ana Stylist",
        "Chris Client",
        "2027-01-11T10:45:00Z",
    )
    day = as_desk.get("/api/v1/appointments?date=2027-01-11").json()
    assert [a["id"] for a in day] == [body["id"]]
    assert as_desk.get("/api/v1/appointments?date=2027-01-12").json() == []
    assert len(as_desk.get("/api/v1/appointments?date=2027-01-10&days=3").json()) == 1
    assert as_desk.get("/api/v1/appointments?date=11-01-2027").status_code == 400


def test_booking_conflict_is_a_409_with_a_code(
    frozen: Any, as_desk: Any, book: Any, ana: Any, cut: Any, client_rec: Any
) -> None:
    book(ana, at(MONDAY, 10))
    res = as_desk.post(
        "/api/v1/appointments",
        {
            "service": cut.pk,
            "staff": ana.pk,
            "client": client_rec.pk,
            "starts_at": "2027-01-11T10:15:00Z",
        },
        format="json",
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "overlap"


def test_stylists_cannot_book(
    frozen: Any, as_ana: Any, skills: None, ana: Any, cut: Any, client_rec: Any
) -> None:
    res = as_ana.post(
        "/api/v1/appointments",
        {
            "service": cut.pk,
            "staff": ana.pk,
            "client": client_rec.pk,
            "starts_at": "2027-01-11T10:00:00Z",
        },
        format="json",
    )
    assert res.status_code == 403


def test_detail_offers_only_allowed_actions(
    frozen: Any, as_desk: Any, as_ana: Any, book: Any, ana: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    assert as_desk.get(f"/api/v1/appointments/{appt.pk}").json()["actions"] == [
        "confirm",
        "check_in",
        "cancel",
    ]
    assert as_ana.get(f"/api/v1/appointments/{appt.pk}").json()["actions"] == ["check_in"]
    detail = as_desk.get(f"/api/v1/appointments/{appt.pk}").json()
    assert detail["events"][0]["kind"] == "booked"


def test_transition_and_errors(frozen: Any, as_desk: Any, as_ana: Any, book: Any, ana: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    url = f"/api/v1/appointments/{appt.pk}/transition"
    assert as_desk.post(url, {"action": "confirm"}, format="json").json()["status"] == "confirmed"
    res = as_desk.post(url, {"action": "start"}, format="json")
    assert (res.status_code, res.json()["error"]["code"]) == (409, "invalid_transition")
    res = as_ana.post(url, {"action": "cancel"}, format="json")
    assert (res.status_code, res.json()["error"]["code"]) == (403, "forbidden")
    assert as_desk.post(url, {"action": "fly"}, format="json").status_code == 400
    frozen(at(MONDAY, 9, 50))
    assert as_ana.post(url, {"action": "check_in"}, format="json").json()["status"] == "checked_in"


def test_reschedule_endpoint(frozen: Any, as_desk: Any, book: Any, ana: Any, ben: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    res = as_desk.post(
        f"/api/v1/appointments/{appt.pk}/reschedule",
        {"starts_at": "2027-01-11T15:00:00Z", "staff": ben.pk},
        format="json",
    )
    assert res.status_code == 200
    assert (res.json()["staff_name"], res.json()["starts_at"]) == (
        "Ben Barber",
        "2027-01-11T15:00:00Z",
    )
    res = as_desk.post(
        f"/api/v1/appointments/{appt.pk}/reschedule",
        {"starts_at": "2027-01-11T17:00:00Z"},
        format="json",
    )
    assert res.json()["error"]["code"] == "outside_hours"


def test_availability_endpoint(frozen: Any, as_desk: Any, skills: None, cut: Any, ana: Any) -> None:
    res = as_desk.get(f"/api/v1/availability?service={cut.pk}&date=2027-01-11&staff={ana.pk}")
    assert res.status_code == 200
    assert res.json()[0] == {
        "start": "2027-01-11T09:00:00Z",
        "end": "2027-01-11T09:45:00Z",
        "staff_ids": [ana.pk],
    }
    assert as_desk.get("/api/v1/availability?date=2027-01-11").status_code == 400


def test_clients_search_detail_history_and_permissions(
    frozen: Any, as_desk: Any, as_ana: Any, book: Any, ana: Any, client_rec: Any
) -> None:
    appt = book(ana, at(MONDAY, 10))
    appt.status = S.CANCELLED
    appt.late_cancellation = True
    appt.save()
    assert [c["id"] for c in as_ana.get("/api/v1/clients?q=chris cli").json()["results"]] == [
        client_rec.pk
    ]
    assert as_ana.get("/api/v1/clients?q=zzz").json()["count"] == 0
    detail = as_ana.get(f"/api/v1/clients/{client_rec.pk}").json()
    assert detail["standing"] == {
        "completed_visits": 0,
        "no_shows": 0,
        "late_cancellations": 1,
        "flagged": False,
    }
    assert len(as_ana.get(f"/api/v1/clients/{client_rec.pk}/appointments").json()) == 1
    assert (
        as_ana.patch(f"/api/v1/clients/{client_rec.pk}", {"notes": "x"}, format="json").status_code
        == 403
    )
    assert (
        as_desk.patch(
            f"/api/v1/clients/{client_rec.pk}", {"notes": "Colour 6.1"}, format="json"
        ).json()["notes"]
        == "Colour 6.1"
    )
    nothing = as_desk.post("/api/v1/clients", {"first_name": "Nobody"}, format="json")
    assert nothing.status_code == 400
    dup = as_desk.post(
        "/api/v1/clients", {"first_name": "Dup", "email": "CHRIS@example.com"}, format="json"
    )
    assert "email" in dup.json()["error"]["fields"]
    ok = as_desk.post(
        "/api/v1/clients", {"first_name": "Phone", "phone": "0123", "email": ""}, format="json"
    )
    assert (ok.status_code, ok.json()["email"]) == (201, None)


def test_due_back_and_report_permissions(
    frozen: Any, as_owner: Any, as_desk: Any, as_ana: Any, book: Any, ana: Any
) -> None:
    old = book(ana, at(MONDAY - timedelta(days=42), 10), now=at(MONDAY - timedelta(days=60), 8))
    old.status = S.COMPLETED
    old.save()
    rows = as_desk.get("/api/v1/due-back").json()
    assert [(r["client_name"], r["due_on"]) for r in rows] == [("Chris Client", "2027-01-11")]
    assert as_ana.get("/api/v1/due-back").status_code == 403
    assert as_desk.get("/api/v1/reports/team").status_code == 403
    report = as_owner.get("/api/v1/reports/team?from=2026-11-30&to=2026-11-30").json()
    assert report["totals"]["completed"] == 1
    assert report["services"] == [{"name": "Cut", "completed": 1, "revenue": "40.00"}]
    assert as_owner.get("/api/v1/reports/team?from=2027-01-10&to=2027-01-01").status_code == 400
