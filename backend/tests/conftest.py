"""Shared fixtures. Integration tests run against a real PostgreSQL database (the exclusion
constraint, row locks and case-insensitive unique indexes are part of what is tested)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
import time_machine

# A Monday in winter: Europe/London is on GMT (UTC+0), so local times read like UTC.
MONDAY = date(2027, 1, 11)
NOW = datetime(2027, 1, 11, 8, 0, tzinfo=UTC)
PASSWORD = "correct-horse-battery"


def at(day: date, hh: int, mm: int = 0) -> datetime:
    """Aware UTC datetime for a wall-clock time in winter London."""
    return datetime.combine(day, time(hh, mm), tzinfo=UTC)


@pytest.fixture(autouse=True)
def _clear_cache() -> Iterator[None]:
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def frozen() -> Iterator[Callable[[datetime], None]]:
    """Freeze the clock; call the fixture again to move it."""
    traveller: list[Any] = []

    def move(when: datetime) -> None:
        if traveller:
            traveller.pop().stop()
        t = time_machine.travel(when, tick=False)
        t.start()
        traveller.append(t)

    move(NOW)
    yield move
    if traveller:
        traveller.pop().stop()


@pytest.fixture
def salon(db: None) -> Any:
    from salon.models import SalonSettings

    s = SalonSettings.load()
    s.name = "Test Salon"
    s.timezone = "Europe/London"
    s.currency = "GBP"
    s.slot_step_minutes = 15
    s.min_notice_minutes = 120
    s.booking_horizon_days = 30
    s.cancel_cutoff_hours = 24
    s.no_show_flag_threshold = 2
    s.online_booking_enabled = True
    s.save()
    return s


def make_user(email: str, name: str, role: str, *, books: bool = True) -> Any:
    from accounts.models import User

    return User.objects.create_user(
        email=email, password=PASSWORD, display_name=name, role=role, takes_bookings=books
    )


@pytest.fixture
def owner(salon: Any) -> Any:
    return make_user("owner@test.dev", "Olivia Owner", "owner", books=False)


@pytest.fixture
def desk(salon: Any) -> Any:
    return make_user("desk@test.dev", "Rita Reception", "reception", books=False)


@pytest.fixture
def ana(salon: Any) -> Any:
    """Stylist working Mon-Fri 09:00-13:00 and 14:00-18:00."""
    from salon.models import WorkingHours

    user = make_user("ana@test.dev", "Ana Stylist", "stylist")
    for weekday in range(5):
        WorkingHours.objects.create(
            staff=user, weekday=weekday, start_time=time(9), end_time=time(13)
        )
        WorkingHours.objects.create(
            staff=user, weekday=weekday, start_time=time(14), end_time=time(18)
        )
    return user


@pytest.fixture
def ben(salon: Any) -> Any:
    """Stylist working Mon-Sat 10:00-16:00."""
    from salon.models import WorkingHours

    user = make_user("ben@test.dev", "Ben Barber", "stylist")
    for weekday in range(6):
        WorkingHours.objects.create(
            staff=user, weekday=weekday, start_time=time(10), end_time=time(16)
        )
    return user


@pytest.fixture
def cut(salon: Any) -> Any:
    from salon.models import Service

    return Service.objects.create(
        name="Cut",
        duration_minutes=45,
        buffer_minutes=15,
        price=Decimal("40.00"),
        rebook_after_days=42,
    )


@pytest.fixture
def colour(salon: Any) -> Any:
    from salon.models import Service

    return Service.objects.create(
        name="Colour",
        duration_minutes=90,
        buffer_minutes=0,
        price=Decimal("95.00"),
        online_bookable=False,
    )


@pytest.fixture
def skills(ana: Any, ben: Any, cut: Any, colour: Any) -> None:
    from salon.models import StaffService

    StaffService.objects.create(staff=ana, service=cut)
    StaffService.objects.create(staff=ana, service=colour)
    StaffService.objects.create(staff=ben, service=cut, duration_override=30)


@pytest.fixture
def client_rec(salon: Any) -> Any:
    from salon.models import Client

    return Client.objects.create(
        first_name="Chris", last_name="Client", email="chris@example.com", phone="07700 900123"
    )


@pytest.fixture
def book(skills: None, client_rec: Any) -> Callable[..., Any]:
    """Book through the service layer with sensible defaults."""
    from salon.services import booking

    def _book(staff: Any, start: datetime, service: Any = None, **kw: Any) -> Any:
        from salon.models import Service

        return booking.book(
            service=service or Service.objects.get(name="Cut"),
            staff=staff,
            start=start,
            client=kw.pop("client", client_rec),
            now=kw.pop("now", NOW),
            **kw,
        )

    return _book


def api_client(user: Any = None) -> Any:
    from rest_framework.test import APIClient

    c = APIClient(enforce_csrf_checks=False)
    if user is not None:
        c.force_login(user)
    return c


@pytest.fixture
def as_owner(owner: Any) -> Any:
    return api_client(owner)


@pytest.fixture
def as_desk(desk: Any) -> Any:
    return api_client(desk)


@pytest.fixture
def as_ana(ana: Any) -> Any:
    return api_client(ana)


@pytest.fixture
def anon() -> Any:
    return api_client()


__all__ = ["MONDAY", "NOW", "PASSWORD", "at", "timedelta"]
