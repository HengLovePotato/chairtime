from __future__ import annotations

from typing import Any

import pytest
from rest_framework.test import APIClient

from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db


def test_login_me_logout_round_trip(owner: Any) -> None:
    c = APIClient(enforce_csrf_checks=True)
    token = c.get("/api/v1/auth/csrf").json()["csrf_token"]
    assert c.cookies["csrftoken"].value
    res = c.post(
        "/api/v1/auth/login",
        {"email": "OWNER@test.dev", "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert res.status_code == 200
    assert res.json()["role"] == "owner"
    assert c.get("/api/v1/auth/me").json()["email"] == "owner@test.dev"
    token = c.cookies["csrftoken"].value  # rotated on login
    assert c.post("/api/v1/auth/logout", HTTP_X_CSRFTOKEN=token).status_code == 204
    assert c.get("/api/v1/auth/me").status_code == 403


def test_wrong_password_gives_a_generic_error(owner: Any) -> None:
    res = APIClient().post(
        "/api/v1/auth/login", {"email": "owner@test.dev", "password": "nope"}, format="json"
    )
    assert res.status_code == 400
    assert res.json() == {
        "error": {"code": "invalid_credentials", "message": "Email or password is wrong."}
    }
    res = APIClient().post(
        "/api/v1/auth/login", {"email": "ghost@test.dev", "password": "nope"}, format="json"
    )
    assert res.json()["error"]["code"] == "invalid_credentials"


def test_deactivated_user_cannot_sign_in(owner: Any) -> None:
    owner.is_active = False
    owner.save()
    res = APIClient().post(
        "/api/v1/auth/login", {"email": "owner@test.dev", "password": PASSWORD}, format="json"
    )
    assert res.status_code == 400


def test_unsafe_requests_need_csrf_for_session_users(owner: Any, salon: Any) -> None:
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(owner)
    res = c.patch("/api/v1/settings", {"name": "X"}, format="json")
    assert res.status_code == 403
    assert "CSRF" in res.json()["error"]["message"]


def test_login_is_throttled(owner: Any) -> None:
    c = APIClient()
    codes = {
        c.post(
            "/api/v1/auth/login", {"email": "owner@test.dev", "password": "bad"}, format="json"
        ).status_code
        for _ in range(21)
    }
    assert 429 in codes


def test_anonymous_is_refused_everywhere_private(anon: Any) -> None:
    for url in ("/api/v1/appointments", "/api/v1/clients", "/api/v1/services", "/api/v1/due-back"):
        res = anon.get(url)
        assert res.status_code == 403, url
        assert res.json()["error"]["code"] == "not_authenticated"


def test_validation_errors_use_the_envelope(anon: Any) -> None:
    res = anon.post("/api/v1/auth/login", {"email": "not-an-email"}, format="json")
    body = res.json()["error"]
    assert body["code"] == "validation_error"
    assert set(body["fields"]) == {"email", "password"}
