"""Pages for clients: book online, then view, move or cancel with a private link."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User

from ..models import Appointment, SalonSettings, Service, Source
from ..services import booking, clock, lifecycle
from ..services.booking import fmt_local
from ..services.errors import DomainError
from .common import int_or_none, parse_moment, salon_of, today
from .desk import _slot_context

FIELDS = ("first_name", "last_name", "email", "phone", "note")


def _team() -> list[User]:
    return list(User.objects.filter(is_active=True, takes_bookings=True).order_by("display_name"))


def online_slots(request: HttpRequest) -> HttpResponse:
    return render(request, "salon/partials/slots.html", _slot_context(request, online=True))


def online(request: HttpRequest) -> HttpResponse:
    salon = salon_of(request)
    services = Service.objects.filter(is_active=True, online_bookable=True)
    source = request.POST if request.method == "POST" else request.GET
    current = today(request)
    context: dict[str, Any] = {
        "services": services,
        "team": _team(),
        "service_id": source.get("service", ""),
        "staff_id": source.get("staff", ""),
        "date": source.get("date") or current.isoformat(),
        "min_date": current.isoformat(),
        "max_date": (current + timedelta(days=salon.booking_horizon_days)).isoformat(),
        "values": {f: source.get(f, "") for f in FIELDS},
        "errors": [],
    }
    if request.method == "POST":
        errors: list[str] = context["errors"]
        values = context["values"]
        service = services.filter(pk=int_or_none(request.POST.get("service")) or 0).first()
        start_raw, _, staff_raw = request.POST.get("slot", "").partition("|")
        start = parse_moment(start_raw)
        member = (
            User.objects.filter(pk=staff_raw, is_active=True, takes_bookings=True).first()
            if staff_raw.isdigit()
            else None
        )
        if service is None:
            errors.append("Choose a service.")
        if start is None:
            errors.append("Choose a time.")
        if not values["first_name"].strip():
            errors.append("Tell us your first name.")
        if not values["phone"].strip():
            errors.append("Add a phone number so we can reach you.")
        try:
            validate_email(values["email"].strip())
        except ValidationError:
            errors.append("Enter a valid email address.")
        if not errors and service is not None and start is not None:
            client = booking.find_or_create_online_client(
                first_name=values["first_name"][:60],
                last_name=values["last_name"][:60],
                email=values["email"],
                phone=values["phone"][:30],
            )
            try:
                created = booking.book(
                    service=service,
                    staff=member,
                    start=start,
                    client=client,
                    now=clock.now(),
                    source=Source.ONLINE,
                    client_note=values["note"][:500],
                )
            except DomainError as error:
                errors.append(error.message)
            else:
                return redirect(f"/my-booking/{created.manage_token}/?new=1")
        return render(request, "salon/public/book.html", context, status=422)
    return render(request, "salon/public/book.html", context)


def _can_change(appointment: Appointment) -> bool:
    salon = SalonSettings.load()
    return appointment.status in ("booked", "confirmed") and clock.now() < (
        appointment.starts_at - timedelta(hours=salon.cancel_cutoff_hours)
    )


def manage(request: HttpRequest, token: str) -> HttpResponse:
    appointment = get_object_or_404(
        Appointment.objects.select_related("service", "staff", "client"), manage_token=token
    )
    return render(
        request,
        "salon/public/manage.html",
        {
            "appointment": appointment,
            "can_change": _can_change(appointment),
            "is_new": request.GET.get("new") == "1",
        },
    )


@require_POST
def manage_cancel(request: HttpRequest, token: str) -> HttpResponse:
    appointment = get_object_or_404(Appointment, manage_token=token)
    try:
        lifecycle.transition(
            appointment.pk, "cancel", now=clock.now(), by_client=True, reason="Cancelled online"
        )
    except DomainError as error:
        messages.error(request, error.message)
    else:
        messages.success(request, "Your appointment is cancelled. Hope to see you another time.")
    return redirect("manage", token=token)


def manage_move(request: HttpRequest, token: str) -> HttpResponse:
    appointment = get_object_or_404(
        Appointment.objects.select_related("service", "staff"), manage_token=token
    )
    if not _can_change(appointment):
        messages.error(request, "This appointment can't be changed online any more.")
        return redirect("manage", token=token)
    if request.method == "POST":
        start_raw, _, staff_raw = request.POST.get("slot", "").partition("|")
        start = parse_moment(start_raw)
        member = User.objects.filter(pk=staff_raw).first() if staff_raw.isdigit() else None
        if start is None:
            messages.error(request, "Choose a new time.")
            return redirect("manage-move", token=token)
        try:
            moved = booking.reschedule(
                appointment.pk, start=start, staff=member, now=clock.now(), by_client=True
            )
        except DomainError as error:
            messages.error(request, error.message)
            return redirect("manage-move", token=token)
        messages.success(request, f"Moved to {fmt_local(moved.starts_at, salon_of(request))}.")
        return redirect("manage", token=token)
    salon = salon_of(request)
    current = today(request)
    local_day = appointment.starts_at.astimezone(salon.tz).date()
    return render(
        request,
        "salon/public/move.html",
        {
            "appointment": appointment,
            "team": [u for u in _team() if u.skills.filter(service=appointment.service).exists()],
            "date": max(local_day, current).isoformat(),
            "min_date": current.isoformat(),
            "max_date": (current + timedelta(days=salon.booking_horizon_days)).isoformat(),
        },
    )


def manage_slots(request: HttpRequest, token: str) -> HttpResponse:
    appointment = get_object_or_404(Appointment, manage_token=token)
    return render(
        request,
        "salon/partials/slots.html",
        _slot_context(request, online=True, exclude=appointment),
    )
