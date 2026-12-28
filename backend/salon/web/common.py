"""Helpers shared by the server-rendered (htmx) views."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime
from functools import wraps
from typing import Any, cast

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse

from accounts.models import User

from ..models import SalonSettings
from ..services import clock


def is_htmx(request: HttpRequest) -> bool:
    """True for requests made by htmx (django-htmx sets ``request.htmx``)."""
    return bool(getattr(request, "htmx", False))


def staff(request: HttpRequest) -> User:
    user = request.user
    assert isinstance(user, User)
    return user


def salon_of(request: HttpRequest) -> SalonSettings:
    return getattr(request, "salon", None) or SalonSettings.load()


def today(request: HttpRequest) -> date:
    return clock.now().astimezone(salon_of(request).tz).date()


def int_or_none(value: str | None) -> int | None:
    """Query-string ids: anything that isn't a plain positive number counts as missing."""
    return int(value) if value and value.isdigit() else None


def parse_day(value: str | None, fallback: date) -> date:
    try:
        return date.fromisoformat(value) if value else fallback
    except ValueError:
        return fallback


def parse_moment(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def front_desk_required[View: Callable[..., HttpResponse]](view: View) -> View:
    @wraps(view)
    @login_required
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not staff(request).is_front_desk:
            raise PermissionDenied("Only the owner or reception can do this.")
        return view(request, *args, **kwargs)

    return cast(View, wrapper)


def owner_required[View: Callable[..., HttpResponse]](view: View) -> View:
    @wraps(view)
    @login_required
    def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if not staff(request).is_owner:
            raise PermissionDenied("Only the salon owner can do this.")
        return view(request, *args, **kwargs)

    return cast(View, wrapper)


def trigger(response: HttpResponse, **events: Any) -> HttpResponse:
    """Attach htmx client events (``HX-Trigger``), e.g. a toast and a refresh."""
    existing = json.loads(response.headers.get("HX-Trigger", "{}") or "{}")
    existing.update(events)
    response.headers["HX-Trigger"] = json.dumps(existing)
    return response


def toast(response: HttpResponse, message: str, level: str = "success") -> HttpResponse:
    return trigger(response, toast={"message": message, "level": level})
