"""Back-office screens: clients, due back, team, services, reports and settings."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, Min, ProtectedError, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User

from ..models import (
    ACTIVE_STATUSES,
    AppointmentStatus,
    Client,
    Service,
    StaffService,
    TimeOff,
    WorkingHours,
)
from ..services import booking, clock, insights, staffing
from .common import (
    front_desk_required,
    is_htmx,
    owner_required,
    parse_day,
    salon_of,
    staff,
    toast,
    today,
)
from .forms import (
    ClientForm,
    NotesForm,
    ServiceForm,
    SettingsForm,
    StaffForm,
    TimeOffForm,
    parse_hours,
)

# ---------------------------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------------------------


@login_required
def clients(request: HttpRequest) -> HttpResponse:
    now = clock.now()
    q = request.GET.get("q", "").strip()
    queryset = Client.objects.annotate(
        visits=Count("appointments", filter=Q(appointments__status=AppointmentStatus.COMPLETED)),
        last_visit=Max(
            "appointments__starts_at",
            filter=Q(appointments__status=AppointmentStatus.COMPLETED),
        ),
        next_visit=Min(
            "appointments__starts_at",
            filter=Q(appointments__status__in=ACTIVE_STATUSES, appointments__starts_at__gte=now),
        ),
        no_shows=Count(
            "appointments",
            filter=Q(
                appointments__status=AppointmentStatus.NO_SHOW,
                appointments__starts_at__gte=now - timedelta(days=365),
            ),
        ),
    ).order_by("first_name", "last_name")
    for term in q.split():
        queryset = queryset.filter(
            Q(first_name__icontains=term)
            | Q(last_name__icontains=term)
            | Q(phone__icontains=term)
            | Q(email__icontains=term)
        )
    page = Paginator(queryset, 25).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "q": q,
        "threshold": salon_of(request).no_show_flag_threshold,
        "can_edit": staff(request).is_front_desk,
    }
    template = "salon/clients/_table.html" if is_htmx(request) else "salon/clients/list.html"
    return render(request, template, context)


@login_required
def client_detail(request: HttpRequest, pk: int) -> HttpResponse:
    client = get_object_or_404(Client, pk=pk)
    now = clock.now()
    visits = client.appointments.select_related("service", "staff").order_by("-starts_at")
    upcoming = [a for a in visits if a.status in ACTIVE_STATUSES and a.starts_at >= now]
    upcoming.reverse()
    history = [a for a in visits if a not in upcoming]
    spend = sum(a.price for a in history if a.status == AppointmentStatus.COMPLETED)
    return render(
        request,
        "salon/clients/detail.html",
        {
            "client": client,
            "standing": booking.client_standing(client, now=now, salon=salon_of(request)),
            "upcoming": upcoming,
            "history": history,
            "spend": spend,
            "notes_form": NotesForm(instance=client),
            "can_edit": staff(request).is_front_desk,
        },
    )


@front_desk_required
def client_form(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    client = get_object_or_404(Client, pk=pk) if pk else None
    form = ClientForm(request.POST or None, instance=client)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved}.")
        return redirect("client", pk=saved.pk)
    return render(request, "salon/clients/form.html", {"form": form, "client": client})


@front_desk_required
@require_POST
def client_notes(request: HttpRequest, pk: int) -> HttpResponse:
    client = get_object_or_404(Client, pk=pk)
    form = NotesForm(request.POST, instance=client)
    if form.is_valid():
        form.save()
    response = render(
        request,
        "salon/clients/_notes.html",
        {"client": client, "notes_form": form, "can_edit": True, "saved": form.is_valid()},
    )
    return toast(response, "Notes saved.") if form.is_valid() else response


@front_desk_required
def due_back(request: HttpRequest) -> HttpResponse:
    salon = salon_of(request)
    now = clock.now()
    current = today(request)
    rows = insights.due_back(today=current, salon=salon, now=now)
    # Pre-fill "Book" with the same service and stylist when they still do it.
    services = {s.name: s.pk for s in Service.objects.filter(is_active=True)}
    staff_ids = {u.display_name: u.pk for u in User.objects.filter(is_active=True)}
    return render(
        request,
        "salon/due_back.html",
        {
            "rows": [
                {
                    "row": r,
                    "overdue": r.days_overdue(current),
                    "due_in": -r.days_overdue(current),
                    "service_id": services.get(r.service_name, ""),
                    "staff_id": staff_ids.get(r.stylist, ""),
                }
                for r in rows
            ],
            "today": current,
        },
    )


# ---------------------------------------------------------------------------------------------
# Team
# ---------------------------------------------------------------------------------------------


@owner_required
def team(request: HttpRequest) -> HttpResponse:
    members = User.objects.order_by("-is_active", "display_name").prefetch_related(
        "working_hours", "skills"
    )
    rows = []
    for member in members:
        weekly = sum(
            (wh.end_time.hour * 60 + wh.end_time.minute)
            - (wh.start_time.hour * 60 + wh.start_time.minute)
            for wh in member.working_hours.all()
        )
        days = sorted({wh.weekday for wh in member.working_hours.all()})
        rows.append(
            {
                "member": member,
                "weekly": weekly,
                "days": [WorkingHours.WEEKDAYS[d] for d in days],
                "skills": len(member.skills.all()),
            }
        )
    return render(request, "salon/team/list.html", {"rows": rows})


def _hours_grid(member: User | None) -> list[dict[str, Any]]:
    blocks: dict[int, list[WorkingHours]] = {}
    if member is not None:
        for wh in member.working_hours.order_by("weekday", "start_time"):
            blocks.setdefault(wh.weekday, []).append(wh)
    grid = []
    for weekday, name in enumerate(WorkingHours.WEEKDAYS):
        day_blocks = blocks.get(weekday, [])
        grid.append(
            {
                "weekday": weekday,
                "name": name,
                "blocks": [
                    {
                        "n": n,
                        "start": f"{day_blocks[n - 1].start_time:%H:%M}"
                        if len(day_blocks) >= n
                        else "",
                        "end": f"{day_blocks[n - 1].end_time:%H:%M}"
                        if len(day_blocks) >= n
                        else "",
                    }
                    for n in (1, 2)
                ],
            }
        )
    return grid


@owner_required
def team_member(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    member = get_object_or_404(User, pk=pk) if pk else None
    form = StaffForm(request.POST or None, instance=member)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Saved {saved}.")
        return redirect("team-member", pk=saved.pk)
    skills = {s.service_id: s for s in member.skills.all()} if member else {}
    context = {
        "form": form,
        "member": member,
        "grid": _hours_grid(member),
        "services": Service.objects.all(),
        "skills": skills,
        "time_off": member.time_off.filter(ends_at__gte=clock.now()) if member else [],
        "time_off_form": TimeOffForm(),
    }
    return render(request, "salon/team/member.html", context)


@owner_required
@require_POST
def team_hours(request: HttpRequest, pk: int) -> HttpResponse:
    member = get_object_or_404(User, pk=pk)
    blocks, errors = parse_hours(request.POST)
    if errors:
        for error in errors:
            messages.error(request, error)
    else:
        staffing.replace_hours(member, blocks)
        messages.success(request, f"Updated {member}'s weekly hours.")
    return redirect("team-member", pk=pk)


@owner_required
@require_POST
def team_skills(request: HttpRequest, pk: int) -> HttpResponse:
    member = get_object_or_404(User, pk=pk)
    chosen = [int(v) for v in request.POST.getlist("service") if v.isdigit()]
    valid = list(Service.objects.filter(pk__in=chosen).values_list("pk", flat=True))
    staffing.replace_skills(member, valid)
    for skill in StaffService.objects.filter(staff=member):
        raw = request.POST.get(f"override_{skill.service_id}", "").strip()
        override = int(raw) if raw.isdigit() and 5 <= int(raw) <= 480 else None
        if skill.duration_override != override:
            skill.duration_override = override
            skill.save(update_fields=["duration_override"])
    messages.success(request, f"Updated what {member} does.")
    return redirect("team-member", pk=pk)


@owner_required
@require_POST
def team_time_off(request: HttpRequest, pk: int) -> HttpResponse:
    member = get_object_or_404(User, pk=pk)
    form = TimeOffForm(request.POST)
    if form.is_valid():
        record = form.save(commit=False)
        record.staff = member
        record.save()
        clashes = member.appointments.filter(
            status__in=ACTIVE_STATUSES, starts_at__lt=record.ends_at, ends_at__gt=record.starts_at
        ).count()
        messages.success(request, "Time off added.")
        if clashes:
            messages.warning(
                request,
                f"{clashes} booked appointment(s) fall in this time off. Move them from the "
                "day sheet.",
            )
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, str(error))
    return redirect("team-member", pk=pk)


@owner_required
@require_POST
def team_time_off_delete(request: HttpRequest, pk: int, off_id: int) -> HttpResponse:
    get_object_or_404(TimeOff, pk=off_id, staff_id=pk).delete()
    messages.success(request, "Time off removed.")
    return redirect("team-member", pk=pk)


# ---------------------------------------------------------------------------------------------
# Services, reports, settings
# ---------------------------------------------------------------------------------------------


@owner_required
def services(request: HttpRequest) -> HttpResponse:
    rows = Service.objects.annotate(performers_count=Count("performers"))
    return render(request, "salon/services/list.html", {"services": rows})


@owner_required
def service_form(request: HttpRequest, pk: int | None = None) -> HttpResponse:
    service = get_object_or_404(Service, pk=pk) if pk else None
    form = ServiceForm(request.POST or None, instance=service)
    if request.method == "POST":
        if "delete" in request.POST and service is not None:
            try:
                service.delete()
            except ProtectedError:
                messages.error(
                    request, "This service has appointments; untick “Offered” to retire it."
                )
                return redirect("service-edit", pk=service.pk)
            messages.success(request, f"Deleted {service}.")
            return redirect("services")
        if form.is_valid():
            saved = form.save()
            messages.success(request, f"Saved {saved}.")
            return redirect("services")
    return render(request, "salon/services/form.html", {"form": form, "service": service})


@owner_required
def reports(request: HttpRequest) -> HttpResponse:
    current = today(request)
    start = parse_day(request.GET.get("from"), current - timedelta(days=27))
    end = parse_day(request.GET.get("to"), current)
    if end < start:
        start, end = end, start
    end = min(end, start + timedelta(days=366))
    members = list(User.objects.filter(takes_bookings=True).order_by("display_name"))
    report = insights.team_report(start, end, salon_of(request), members)
    presets = [
        ("Last 7 days", current - timedelta(days=6), current),
        ("Last 28 days", current - timedelta(days=27), current),
        ("This month", current.replace(day=1), current),
    ]
    return render(
        request,
        "salon/reports.html",
        {"report": report, "start": start, "end": end, "presets": presets},
    )


@owner_required
def settings_view(request: HttpRequest) -> HttpResponse:
    salon = salon_of(request)
    form = SettingsForm(request.POST or None, instance=salon)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("settings")
    return render(request, "salon/settings.html", {"form": form})
