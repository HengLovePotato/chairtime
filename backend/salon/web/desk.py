"""Front-of-house screens: the day sheet, appointment panel, booking and moving."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from accounts.models import User

from ..models import Appointment, Client, Service, Source, StaffService
from ..services import booking, clock, insights, lifecycle
from ..services.availability import Slot, find_slots
from ..services.booking import fmt_local
from ..services.errors import DomainError
from .common import (
    front_desk_required,
    int_or_none,
    is_htmx,
    parse_day,
    parse_moment,
    salon_of,
    staff,
    toast,
    today,
    trigger,
)


def bookable_team() -> list[User]:
    return list(User.objects.filter(is_active=True, takes_bookings=True).order_by("display_name"))


# ---------------------------------------------------------------------------------------------
# Day sheet
# ---------------------------------------------------------------------------------------------


@login_required
def day(request: HttpRequest) -> HttpResponse:
    salon = salon_of(request)
    current = today(request)
    the_day = parse_day(request.GET.get("date"), current)
    team = bookable_team()
    sheet = insights.day_sheet(the_day, salon, team)
    appointments = [
        b.appointment for c in sheet.columns for b in c.blocks if b.appointment is not None
    ]
    working = sum(c.working_minutes for c in sheet.columns)
    booked = sum(c.booked_minutes for c in sheet.columns)
    context = {
        "sheet": sheet,
        "day": the_day,
        "today": current,
        "is_today": the_day == current,
        "prev_day": the_day - timedelta(days=1),
        "next_day": the_day + timedelta(days=1),
        "stats": {
            "count": len(appointments),
            "booked": booked,
            "utilisation": round(100 * booked / working) if working else 0,
            "takings": sum((a.price for a in appointments), Decimal("0")),
            "waiting": sum(1 for a in appointments if a.status == "checked_in"),
        },
        "open_id": request.GET.get("open", ""),
        "me": staff(request),
    }
    template = "salon/day/_sheet.html" if is_htmx(request) else "salon/day/page.html"
    return render(request, template, context)


# ---------------------------------------------------------------------------------------------
# Appointment panel and actions
# ---------------------------------------------------------------------------------------------


def _panel_context(request: HttpRequest, appointment: Appointment) -> dict[str, Any]:
    salon = salon_of(request)
    now = clock.now()
    return {
        "appointment": appointment,
        "actions": lifecycle.available_actions(appointment, staff(request), now),
        "events": appointment.events.select_related("actor").order_by("-at", "-id"),
        "standing": booking.client_standing(appointment.client, now=now, salon=salon),
        "can_move": staff(request).is_front_desk and appointment.status in ("booked", "confirmed"),
    }


def _load(pk: int) -> Appointment:
    return get_object_or_404(
        Appointment.objects.select_related("client", "staff", "service"), pk=pk
    )


@login_required
def appointment(request: HttpRequest, pk: int) -> HttpResponse:
    obj = _load(pk)
    context = _panel_context(request, obj)
    if is_htmx(request):
        return render(request, "salon/appointments/_panel.html", context)
    return render(request, "salon/appointments/page.html", context)


@login_required
@require_POST
def act(request: HttpRequest, pk: int, action: str) -> HttpResponse:
    obj = _load(pk)
    try:
        obj = lifecycle.transition(
            obj.pk,
            action,
            now=clock.now(),
            actor=staff(request),
            reason=request.POST.get("reason", ""),
        )
    except DomainError as error:
        if not is_htmx(request):
            messages.error(request, error.message)
            return redirect("appointment", pk=pk)
        response = render(
            request,
            "salon/appointments/_panel.html",
            {**_panel_context(request, _load(pk)), "error": error.message},
        )
        return toast(response, error.message, "error")
    label = lifecycle.ACTIONS[action].label
    message = f"{label}: {obj.client} · {obj.service}"
    if not is_htmx(request):
        messages.success(request, message)
        return redirect("appointment", pk=pk)
    response = render(request, "salon/appointments/_panel.html", _panel_context(request, obj))
    return trigger(toast(response, message), **{"day-changed": True})


# ---------------------------------------------------------------------------------------------
# Booking and moving
# ---------------------------------------------------------------------------------------------


def group_slots(slots: list[Slot], salon_tz: Any) -> list[tuple[str, list[Slot]]]:
    """Split slots into Morning / Afternoon / Evening by local hour."""
    groups: dict[str, list[Slot]] = defaultdict(list)
    for slot in slots:
        hour = slot.start.astimezone(salon_tz).hour
        name = "Morning" if hour < 12 else "Afternoon" if hour < 17 else "Evening"
        groups[name].append(slot)
    return [(name, groups[name]) for name in ("Morning", "Afternoon", "Evening") if groups[name]]


def _slot_context(
    request: HttpRequest,
    *,
    online: bool,
    exclude: Appointment | None = None,
) -> dict[str, Any]:
    salon = salon_of(request)
    service_id = exclude.service_id if exclude else int_or_none(request.GET.get("service"))
    service = Service.objects.filter(pk=service_id, is_active=True).first() if service_id else None
    staff_id = int_or_none(request.GET.get("staff"))
    member = (
        User.objects.filter(pk=staff_id, is_active=True, takes_bookings=True).first()
        if staff_id
        else None
    )
    the_day = parse_day(request.GET.get("date"), today(request))
    slots: list[Slot] = []
    if service is not None:
        slots = find_slots(
            service,
            the_day,
            now=clock.now(),
            staff=member,
            online=online,
            salon=salon,
            exclude_appointment_id=exclude.pk if exclude else None,
        )
    names = {u.pk: u.display_name for u in User.objects.filter(takes_bookings=True)}
    return {
        "service": service,
        "member": member,
        "day": the_day,
        "groups": group_slots(slots, salon.tz),
        "names": names,
        "online": online,
        "selected": request.GET.get("slot", ""),
        # When moving, "anyone" must still name a stylist (the fairest free one).
        "pin_staff": exclude is not None,
    }


@front_desk_required
def slots(request: HttpRequest) -> HttpResponse:
    return render(request, "salon/partials/slots.html", _slot_context(request, online=False))


@front_desk_required
def client_pick(request: HttpRequest) -> HttpResponse:
    q = request.GET.get("q", "").strip()
    results: list[Client] = []
    if len(q) >= 2:
        queryset = Client.objects.all()
        for term in q.split():
            queryset = queryset.filter(
                Q(first_name__icontains=term)
                | Q(last_name__icontains=term)
                | Q(phone__icontains=term)
                | Q(email__icontains=term)
            )
        results = list(queryset[:8])
    return render(request, "salon/partials/client_pick.html", {"results": results, "q": q})


def _split_slot(value: str) -> tuple[datetime | None, User | None]:
    """Slot radios carry ``<ISO start>|<staff id or empty for anyone>``."""
    start_raw, _, staff_raw = value.partition("|")
    member = (
        User.objects.filter(pk=staff_raw, is_active=True).first() if staff_raw.isdigit() else None
    )
    return parse_moment(start_raw), member


@front_desk_required
def book(request: HttpRequest) -> HttpResponse:
    services = Service.objects.filter(is_active=True)
    team = bookable_team()
    source = request.POST if request.method == "POST" else request.GET
    context: dict[str, Any] = {
        "services": services,
        "team": team,
        "service_id": source.get("service", ""),
        "staff_id": source.get("staff", ""),
        "date": source.get("date") or today(request).isoformat(),
        "client": Client.objects.filter(pk=int_or_none(source.get("client")) or 0).first(),
        "notes": source.get("notes", ""),
        "skills": _skills_map(),
    }
    if request.method == "POST":
        start, member = _split_slot(request.POST.get("slot", ""))
        service = services.filter(pk=int_or_none(request.POST.get("service")) or 0).first()
        client = context["client"]
        errors: list[str] = []
        new_client = None
        if client is None and request.POST.get("new_first_name", "").strip():
            from .forms import ClientForm

            form = ClientForm(
                {
                    "first_name": request.POST.get("new_first_name", ""),
                    "last_name": request.POST.get("new_last_name", ""),
                    "phone": request.POST.get("new_phone", ""),
                    "email": request.POST.get("new_email", ""),
                }
            )
            if form.is_valid():
                new_client = form
            else:
                errors.extend(str(e) for errs in form.errors.values() for e in errs)
        if service is None:
            errors.append("Choose a service.")
        if start is None:
            errors.append("Choose a time.")
        if client is None and new_client is None and not errors:
            errors.append("Choose a client or add a new one.")
        if not errors and service is not None and start is not None:
            if new_client is not None:
                client = new_client.save()
            try:
                created = booking.book(
                    service=service,
                    staff=member,
                    start=start,
                    client=client,
                    now=clock.now(),
                    source=Source.DESK,
                    actor=staff(request),
                    notes=request.POST.get("notes", "")[:500],
                )
            except DomainError as error:
                errors.append(error.message)
            else:
                messages.success(
                    request,
                    f"Booked {created.client} for {created.service} with {created.staff}, "
                    f"{fmt_local(created.starts_at, salon_of(request))}.",
                )
                local_day = created.starts_at.astimezone(salon_of(request).tz).date()
                query = urlencode({"date": local_day.isoformat(), "open": str(created.pk)})
                return redirect(f"{reverse('day')}?{query}")
        context["errors"] = errors
        context["new_client"] = {
            k: request.POST.get(f"new_{k}", "")
            for k in ("first_name", "last_name", "phone", "email")
        }
        return render(request, "salon/book/page.html", context, status=422)
    return render(request, "salon/book/page.html", context)


def _skills_map() -> dict[int, list[int]]:
    """service id -> staff ids, so the form can hint who does what."""
    mapping: dict[int, list[int]] = defaultdict(list)
    for service_id, staff_id in StaffService.objects.values_list("service_id", "staff_id"):
        mapping[service_id].append(staff_id)
    return dict(mapping)


@front_desk_required
def move(request: HttpRequest, pk: int) -> HttpResponse:
    obj = _load(pk)
    if request.method == "POST":
        start, member = _split_slot(request.POST.get("slot", ""))
        if start is None:
            messages.error(request, "Choose a new time.")
            return redirect("appointment-move", pk=pk)
        try:
            booking.reschedule(
                obj.pk, start=start, staff=member, now=clock.now(), actor=staff(request)
            )
        except DomainError as error:
            messages.error(request, error.message)
            return redirect("appointment-move", pk=pk)
        obj.refresh_from_db()
        messages.success(request, f"Moved to {fmt_local(obj.starts_at, salon_of(request))}.")
        local_day = obj.starts_at.astimezone(salon_of(request).tz).date()
        query = urlencode({"date": local_day.isoformat(), "open": str(obj.pk)})
        return redirect(f"{reverse('day')}?{query}")
    team = [u for u in bookable_team() if StaffService.objects.filter(staff=u, service=obj.service)]
    local_day = obj.starts_at.astimezone(salon_of(request).tz).date()
    return render(
        request,
        "salon/appointments/move.html",
        {"appointment": obj, "team": team, "date": max(local_day, today(request)).isoformat()},
    )


@front_desk_required
def move_slots(request: HttpRequest, pk: int) -> HttpResponse:
    context = _slot_context(request, online=False, exclude=_load(pk))
    return render(request, "salon/partials/slots.html", context)
