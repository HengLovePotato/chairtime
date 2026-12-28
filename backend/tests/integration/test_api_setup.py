"""Settings, services, staff, rota, skills and time off through the API."""

from __future__ import annotations

from typing import Any

import pytest

from salon.models import StaffService, WorkingHours
from tests.conftest import MONDAY, at

pytestmark = pytest.mark.django_db


def test_settings_readable_by_team_writable_by_owner(
    as_owner: Any, as_desk: Any, as_ana: Any
) -> None:
    assert as_ana.get("/api/v1/settings").json()["timezone"] == "Europe/London"
    assert as_desk.patch("/api/v1/settings", {"name": "Nope"}, format="json").status_code == 403
    res = as_owner.patch("/api/v1/settings", {"name": "New Name", "currency": "eur"}, format="json")
    assert res.status_code == 200
    assert (res.json()["name"], res.json()["currency"]) == ("New Name", "EUR")


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"timezone": "Mars/Olympus"}, "timezone"),
        ({"slot_step_minutes": 7}, "slot_step_minutes"),
        ({"currency": "EURO"}, "currency"),
    ],
)
def test_settings_validation(as_owner: Any, payload: dict[str, Any], field: str) -> None:
    res = as_owner.patch("/api/v1/settings", payload, format="json")
    assert res.status_code == 400
    assert field in res.json()["error"]["fields"]


def test_service_crud_and_rules(as_owner: Any, as_desk: Any, cut: Any, book: Any, ana: Any) -> None:
    assert len(as_desk.get("/api/v1/services").json()) == 2
    assert (
        as_desk.post(
            "/api/v1/services", {"name": "X", "duration_minutes": 30}, format="json"
        ).status_code
        == 403
    )
    res = as_owner.post(
        "/api/v1/services",
        {"name": "Fringe trim", "duration_minutes": 10, "price": "8.00"},
        format="json",
    )
    assert res.status_code == 201
    dup = as_owner.post(
        "/api/v1/services", {"name": "fringe TRIM", "duration_minutes": 10}, format="json"
    )
    assert dup.json()["error"]["fields"]["name"] == ["A service with this name already exists."]
    bad = as_owner.post(
        "/api/v1/services", {"name": "Marathon", "duration_minutes": 900}, format="json"
    )
    assert "duration_minutes" in bad.json()["error"]["fields"]
    assert as_owner.delete(f"/api/v1/services/{res.json()['id']}").status_code == 204
    book(ana, at(MONDAY, 10))
    used = as_owner.delete(f"/api/v1/services/{cut.pk}")
    assert used.status_code == 409
    assert used.json()["error"]["code"] == "in_use"


def test_staff_create_update_and_owner_guard(as_owner: Any, as_desk: Any, owner: Any) -> None:
    payload = {
        "email": "New@Test.dev",
        "display_name": "Nia New",
        "role": "stylist",
        "password": "a-long-password",
    }
    assert as_desk.post("/api/v1/staff", payload, format="json").status_code == 403
    res = as_owner.post("/api/v1/staff", payload, format="json")
    assert res.status_code == 201
    assert res.json()["email"] == "new@test.dev"
    assert "password" not in res.json()
    assert as_owner.post("/api/v1/staff", payload, format="json").status_code == 400
    res = as_owner.patch(f"/api/v1/staff/{owner.pk}", {"role": "stylist"}, format="json")
    assert res.status_code == 400
    assert "at least one active owner" in str(res.json())


def test_rota_and_skills_replace_wholesale(
    as_owner: Any, as_ana: Any, ana: Any, cut: Any, colour: Any
) -> None:
    url = f"/api/v1/staff/{ana.pk}/hours"
    blocks = {
        "blocks": [
            {"weekday": 0, "start_time": "10:00", "end_time": "12:00"},
            {"weekday": 0, "start_time": "13:00", "end_time": "17:00"},
        ]
    }
    assert as_ana.put(url, blocks, format="json").status_code == 403
    assert len(as_owner.put(url, blocks, format="json").json()) == 2
    assert WorkingHours.objects.filter(staff=ana).count() == 2
    overlap = {
        "blocks": [
            {"weekday": 1, "start_time": "10:00", "end_time": "12:00"},
            {"weekday": 1, "start_time": "11:00", "end_time": "13:00"},
        ]
    }
    assert "overlap" in str(as_owner.put(url, overlap, format="json").json())
    backwards = {"blocks": [{"weekday": 1, "start_time": "12:00", "end_time": "10:00"}]}
    assert as_owner.put(url, backwards, format="json").status_code == 400
    res = as_owner.put(
        f"/api/v1/staff/{ana.pk}/services", {"service_ids": [cut.pk, colour.pk]}, format="json"
    )
    assert res.json()["service_ids"] == sorted([cut.pk, colour.pk])
    as_owner.put(f"/api/v1/staff/{ana.pk}/services", {"service_ids": [cut.pk]}, format="json")
    assert list(StaffService.objects.filter(staff=ana).values_list("service_id", flat=True)) == [
        cut.pk
    ]
    assert (
        as_owner.put(
            f"/api/v1/staff/{ana.pk}/services", {"service_ids": [999]}, format="json"
        ).status_code
        == 400
    )


def test_time_off_scoped_for_stylists(as_owner: Any, as_ana: Any, ana: Any, ben: Any) -> None:
    for member in (ana, ben):
        res = as_owner.post(
            "/api/v1/time-off",
            {
                "staff": member.pk,
                "starts_at": "2027-02-01T09:00:00Z",
                "ends_at": "2027-02-01T17:00:00Z",
                "reason": "Holiday",
            },
            format="json",
        )
        assert res.status_code == 201
    assert len(as_owner.get("/api/v1/time-off").json()) == 2
    assert [t["staff"] for t in as_ana.get("/api/v1/time-off").json()] == [ana.pk]
    bad = as_owner.post(
        "/api/v1/time-off",
        {"staff": ana.pk, "starts_at": "2027-02-02T09:00:00Z", "ends_at": "2027-02-02T08:00:00Z"},
        format="json",
    )
    assert bad.status_code == 400
    assert (
        as_ana.post(
            "/api/v1/time-off",
            {
                "staff": ana.pk,
                "starts_at": "2027-02-02T09:00:00Z",
                "ends_at": "2027-02-02T10:00:00Z",
            },
            format="json",
        ).status_code
        == 403
    )
