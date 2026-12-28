from __future__ import annotations

import threading
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction

from salon.models import Appointment, AppointmentStatus, Client, Service, Source
from salon.services import booking
from salon.services.errors import DomainError, SlotUnavailable, TransitionNotAllowed
from tests.conftest import MONDAY, NOW, at

pytestmark = pytest.mark.django_db


def test_book_snapshots_price_and_records_event(book: Any, ana: Any, cut: Service) -> None:
    appt = book(ana, at(MONDAY, 10), notes="Bring photos")
    assert appt.ends_at == at(MONDAY, 10, 45)
    assert appt.blocked_until == at(MONDAY, 11)
    assert appt.price == Decimal("40.00")
    cut.price = Decimal("55")
    cut.save()
    appt.refresh_from_db()
    assert appt.price == Decimal("40.00")
    (event,) = appt.events.all()
    assert event.kind == "booked"
    assert event.to_status == AppointmentStatus.BOOKED
    assert "Mon 11 Jan, 10:00" in event.detail


def test_anyone_picks_the_least_booked_stylist(book: Any, ana: Any, ben: Any) -> None:
    book(ben, at(MONDAY, 14))
    assert book(None, at(MONDAY, 11)).staff == ana
    book(ana, at(MONDAY, 15))
    book(ana, at(MONDAY, 16))
    assert book(None, at(MONDAY, 12)).staff == ben


def test_anyone_refuses_when_nobody_is_free(book: Any, ana: Any) -> None:
    book(ana, at(MONDAY, 9))
    with pytest.raises(SlotUnavailable):
        book(None, at(MONDAY, 9))  # Ben starts at 10


def test_double_booking_is_refused(book: Any, ana: Any) -> None:
    book(ana, at(MONDAY, 10))
    with pytest.raises(SlotUnavailable) as raised:
        book(ana, at(MONDAY, 10, 30))
    assert raised.value.code == "overlap"


def test_exclusion_constraint_is_the_last_line_of_defence(
    book: Any, ana: Any, cut: Service, client_rec: Client
) -> None:
    first = book(ana, at(MONDAY, 10))
    with pytest.raises(IntegrityError, match="appointment_no_double_booking"), transaction.atomic():
        Appointment.objects.create(
            client=client_rec,
            staff=ana,
            service=cut,
            starts_at=at(MONDAY, 10, 50),
            ends_at=at(MONDAY, 11, 35),
            blocked_until=at(MONDAY, 11, 50),
            price=1,
        )
    # Back-to-back is fine because ranges are half-open, and cancelled rows don't block.
    Appointment.objects.create(
        client=client_rec,
        staff=ana,
        service=cut,
        starts_at=at(MONDAY, 11),
        ends_at=at(MONDAY, 11, 45),
        blocked_until=at(MONDAY, 12),
        price=1,
    )
    first.status = AppointmentStatus.CANCELLED
    first.save()
    Appointment.objects.create(
        client=client_rec,
        staff=ana,
        service=cut,
        starts_at=at(MONDAY, 10),
        ends_at=at(MONDAY, 10, 45),
        blocked_until=at(MONDAY, 11),
        price=1,
    )


@pytest.mark.parametrize(
    ("field", "value", "constraint"),
    [
        ("ends_at", "starts_at", "appointment_order"),
        ("status", "lost", "appointment_status_valid"),
        ("price", Decimal("-1"), "appointment_price_non_negative"),
        ("late_cancellation", True, "appointment_late_flag_only_when_cancelled"),
    ],
)
def test_check_constraints(book: Any, ana: Any, field: str, value: Any, constraint: str) -> None:
    appt = book(ana, at(MONDAY, 10))
    setattr(appt, field, getattr(appt, value) if value == "starts_at" else value)
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        appt.save()


def test_service_and_client_constraints(salon: Any) -> None:
    Client.objects.create(first_name="A", email="same@example.com")
    with pytest.raises(IntegrityError, match="client_email_ci_unique"), transaction.atomic():
        Client.objects.create(first_name="B", email="SAME@example.com")
    Client.objects.create(first_name="C", email=None)
    Client.objects.create(first_name="D", email=None)
    with pytest.raises(IntegrityError, match="service_duration_range"), transaction.atomic():
        Service.objects.create(name="Too long", duration_minutes=600)
    Service.objects.create(name="Fringe", duration_minutes=10)
    with pytest.raises(IntegrityError, match="service_name_ci_unique"), transaction.atomic():
        Service.objects.create(name="FRINGE", duration_minutes=10)


@pytest.mark.django_db(transaction=True)
def test_parallel_bookings_for_one_slot_give_exactly_one_winner(
    salon: Any, skills: None, ana: Any, cut: Service
) -> None:
    clients = [Client.objects.create(first_name=f"P{i}", phone=str(i)) for i in range(8)]
    barrier = threading.Barrier(len(clients))
    results: list[str] = []
    lock = threading.Lock()

    def attempt(client: Client) -> None:
        try:
            barrier.wait()
            booking.book(service=cut, staff=ana, start=at(MONDAY, 10), client=client, now=NOW)
            outcome = "ok"
        except SlotUnavailable as error:
            outcome = error.code
        finally:
            connection.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt, args=(c,)) for c in clients]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(results) == ["ok"] + ["overlap"] * 7
    assert Appointment.objects.filter(staff=ana).count() == 1


@pytest.mark.django_db(transaction=True)
def test_parallel_anyone_bookings_spread_over_free_stylists(
    salon: Any, skills: None, ana: Any, ben: Any, cut: Service
) -> None:
    clients = [Client.objects.create(first_name=f"Q{i}", phone=str(i)) for i in range(4)]
    barrier = threading.Barrier(len(clients))
    results: list[str] = []

    def attempt(client: Client) -> None:
        try:
            barrier.wait()
            appt = booking.book(
                service=cut, staff=None, start=at(MONDAY, 11), client=client, now=NOW
            )
            results.append(appt.staff.display_name)
        except SlotUnavailable:
            results.append("full")
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt, args=(c,)) for c in clients]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(results) == ["Ana Stylist", "Ben Barber", "full", "full"]


def test_online_booking_finds_returning_client_by_email(
    salon: Any, skills: None, cut: Service, client_rec: Client
) -> None:
    same = booking.find_or_create_online_client(
        first_name="Christopher", last_name="", email="CHRIS@example.com", phone=""
    )
    assert same.pk == client_rec.pk
    fresh = booking.find_or_create_online_client(
        first_name="New", last_name="Person", email="new@example.com", phone="0123"
    )
    assert fresh.pk != client_rec.pk
    assert fresh.email == "new@example.com"


def test_flagged_client_must_call_to_book_online(
    book: Any, ana: Any, client_rec: Client, salon: Any
) -> None:
    for day in (1, 2):
        appt = book(
            ana, at(MONDAY - timedelta(days=7 * day), 10), now=at(MONDAY - timedelta(days=30), 8)
        )
        appt.status = AppointmentStatus.NO_SHOW
        appt.save()
    assert booking.client_standing(client_rec, now=NOW, salon=salon).flagged
    with pytest.raises(DomainError) as raised:
        book(ana, at(MONDAY, 14), source=Source.ONLINE)
    assert raised.value.code == "call_to_book"
    book(ana, at(MONDAY, 14))  # the front desk can still book them


def test_online_booking_can_be_switched_off(book: Any, ana: Any, salon: Any) -> None:
    salon.online_booking_enabled = False
    salon.save()
    with pytest.raises(DomainError, match="switched off"):
        book(ana, at(MONDAY, 14), source=Source.ONLINE)


def test_reschedule_by_desk_moves_and_logs(book: Any, ana: Any, ben: Any, desk: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    moved = booking.reschedule(appt.pk, start=at(MONDAY, 14), staff=ben, now=NOW, actor=desk)
    assert (moved.staff, moved.starts_at, moved.ends_at) == (
        ben,
        at(MONDAY, 14),
        at(MONDAY, 14, 30),
    )
    event = moved.events.last()
    assert event.kind == "rescheduled"
    assert "with Ana Stylist → Mon 11 Jan, 14:00 with Ben Barber" in event.detail


def test_reschedule_can_shift_within_its_own_time(book: Any, ana: Any, desk: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    moved = booking.reschedule(appt.pk, start=at(MONDAY, 10, 15), now=NOW, actor=desk)
    assert moved.starts_at == at(MONDAY, 10, 15)


def test_reschedule_by_client_respects_cutoff_and_needs_reconfirming(book: Any, ana: Any) -> None:
    appt = book(ana, at(MONDAY + timedelta(days=2), 10))
    appt.status = AppointmentStatus.CONFIRMED
    appt.save()
    moved = booking.reschedule(
        appt.pk, start=at(MONDAY + timedelta(days=2), 15), now=NOW, by_client=True
    )
    assert moved.status == AppointmentStatus.BOOKED
    assert moved.events.last().actor_label == "Client (online)"
    with pytest.raises(TransitionNotAllowed) as raised:
        booking.reschedule(
            appt.pk,
            start=at(MONDAY + timedelta(days=2), 16),
            now=at(MONDAY + timedelta(days=1), 16),
            by_client=True,
        )
    assert raised.value.code == "past_cutoff"


def test_reschedule_refuses_finished_or_unpermitted(book: Any, ana: Any) -> None:
    appt = book(ana, at(MONDAY, 10))
    with pytest.raises(DomainError) as raised:
        booking.reschedule(appt.pk, start=at(MONDAY, 11), now=NOW, actor=ana)
    assert raised.value.code == "forbidden"
    appt.status = AppointmentStatus.COMPLETED
    appt.save()
    with pytest.raises(TransitionNotAllowed):
        booking.reschedule(appt.pk, start=at(MONDAY, 11), now=NOW, by_client=True)
