"""REST API (``/api/v1``). Thin views: validation in serializers, rules in ``salon.services``."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from django.contrib.auth import authenticate, login, logout
from django.db.models import ProtectedError, Q, QuerySet
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import generics, mixins, serializers, status, viewsets
from rest_framework.decorators import (
    action,
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.models import User

from ..models import Appointment, Client, SalonSettings, Service, Source, TimeOff
from ..services import booking, clock, insights, lifecycle, staffing
from ..services.availability import day_bounds, find_slots
from ..services.errors import DomainError, NotPermitted
from . import serializers as s
from .permissions import IsFrontDesk, IsOwner, ReadAnyWriteFrontDesk, ReadAnyWriteOwner


def staff_user(request: Request) -> User:
    user = request.user
    assert isinstance(user, User)
    return user


def parse_date(value: str | None, field: str, default: date | None = None) -> date:
    if not value:
        if default is None:
            raise ValidationError({field: "This query parameter is required (YYYY-MM-DD)."})
        return default
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValidationError({field: "Use the YYYY-MM-DD format."}) from error


def int_param(value: str, field: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        raise ValidationError({field: "Use a numeric id."}) from error


# ---------------------------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------------------------


@extend_schema(
    tags=["auth"],
    responses=inline_serializer("Csrf", {"csrf_token": serializers.CharField()}),
    summary="Get a CSRF token (also set as the csrftoken cookie)",
)
@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request: Request) -> Response:
    return Response({"csrf_token": get_token(request)})


class LoginView(APIView):
    permission_classes = (AllowAny,)
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "login"

    @extend_schema(tags=["auth"], request=s.LoginSerializer, responses=s.MeSerializer)
    def post(self, request: Request) -> Response:
        data = s.LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = authenticate(
            request._request,
            email=data.validated_data["email"],
            password=data.validated_data["password"],
        )
        if user is None:
            raise DomainError("invalid_credentials", "Email or password is wrong.", http_status=400)
        login(request._request, user)
        return Response(s.MeSerializer(user).data)


class LogoutView(APIView):
    @extend_schema(tags=["auth"], request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(tags=["auth"], responses=s.MeSerializer)
    def get(self, request: Request) -> Response:
        return Response(s.MeSerializer(request.user).data)


# ---------------------------------------------------------------------------------------------
# Salon set-up
# ---------------------------------------------------------------------------------------------


@extend_schema(tags=["settings"])
class SettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = s.SalonSettingsSerializer
    permission_classes = (ReadAnyWriteOwner,)
    http_method_names = ["get", "patch"]

    def get_object(self) -> SalonSettings:
        return SalonSettings.load()


@extend_schema(tags=["services"])
class ServiceViewSet(viewsets.ModelViewSet):
    serializer_class = s.ServiceSerializer
    permission_classes = (ReadAnyWriteOwner,)
    queryset = Service.objects.all()
    pagination_class = None

    def perform_destroy(self, instance: Service) -> None:
        try:
            instance.delete()
        except ProtectedError as error:
            raise DomainError(
                "in_use", "This service has appointments; switch it off instead of deleting."
            ) from error


@extend_schema(tags=["staff"])
class StaffViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = s.StaffSerializer
    permission_classes = (ReadAnyWriteOwner,)
    pagination_class = None
    http_method_names = ["get", "post", "patch", "put"]

    def get_queryset(self) -> QuerySet[User]:
        queryset = User.objects.order_by("display_name")
        if self.request.query_params.get("bookable") == "1":
            queryset = queryset.filter(is_active=True, takes_bookings=True)
        return queryset

    @extend_schema(request=s.WeeklyHoursSerializer, responses=s.WorkingHoursSerializer(many=True))
    @action(detail=True, methods=["get", "put"], url_path="hours")
    def hours(self, request: Request, pk: str | None = None) -> Response:
        member = self.get_object()
        if request.method == "PUT":
            if not staff_user(request).is_owner:
                raise NotPermitted("forbidden", "Only the salon owner can change the rota.")
            data = s.WeeklyHoursSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            staffing.replace_hours(member, data.validated_data["blocks"])
        return Response(s.WorkingHoursSerializer(member.working_hours.all(), many=True).data)

    @extend_schema(request=s.StaffSkillsSerializer, responses=s.StaffSerializer)
    @action(detail=True, methods=["put"], url_path="services")
    def services(self, request: Request, pk: str | None = None) -> Response:
        member = self.get_object()
        data = s.StaffSkillsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        staffing.replace_skills(member, data.validated_data["service_ids"])
        return Response(s.StaffSerializer(member).data)


@extend_schema(tags=["staff"])
class TimeOffViewSet(viewsets.ModelViewSet):
    serializer_class = s.TimeOffSerializer
    permission_classes = (ReadAnyWriteOwner,)
    pagination_class = None
    queryset = TimeOff.objects.all()

    def get_queryset(self) -> QuerySet[TimeOff]:
        queryset = TimeOff.objects.select_related("staff")
        user = staff_user(self.request)
        if not user.is_front_desk:
            queryset = queryset.filter(staff=user)
        if staff_id := self.request.query_params.get("staff"):
            queryset = queryset.filter(staff_id=int_param(staff_id, "staff"))
        return queryset


# ---------------------------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------------------------


@extend_schema(
    tags=["clients"],
    parameters=[OpenApiParameter("q", str, description="Search name, email or phone")],
)
class ClientViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = (ReadAnyWriteFrontDesk,)
    http_method_names = ["get", "post", "patch", "put"]

    def get_serializer_class(self) -> type[serializers.BaseSerializer[Any]]:
        return s.ClientDetailSerializer if self.action == "retrieve" else s.ClientSerializer

    def get_queryset(self) -> QuerySet[Client]:
        queryset = Client.objects.all()
        if q := self.request.query_params.get("q", "").strip():
            for term in q.split():
                queryset = queryset.filter(
                    Q(first_name__icontains=term)
                    | Q(last_name__icontains=term)
                    | Q(email__icontains=term)
                    | Q(phone__icontains=term)
                )
        return queryset

    def get_serializer_context(self) -> dict[str, Any]:
        context = dict(super().get_serializer_context())
        if self.action == "retrieve":
            standing = booking.client_standing(
                self.get_object(), now=clock.now(), salon=SalonSettings.load()
            )
            context["standing"] = standing.__dict__
        return context

    @extend_schema(responses=s.AppointmentSerializer(many=True))
    @action(detail=True, methods=["get"])
    def appointments(self, request: Request, pk: str | None = None) -> Response:
        client = self.get_object()
        visits = client.appointments.select_related("service", "staff", "client").order_by(
            "-starts_at"
        )
        return Response(s.AppointmentSerializer(visits, many=True).data)


# ---------------------------------------------------------------------------------------------
# Appointments and availability
# ---------------------------------------------------------------------------------------------


@extend_schema(
    tags=["appointments"],
    parameters=[
        OpenApiParameter("date", OpenApiTypes.DATE, description="Local salon date"),
        OpenApiParameter("days", int, description="Number of days from date (default 1, max 31)"),
        OpenApiParameter("staff", int),
        OpenApiParameter("status", str),
    ],
)
class AppointmentViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    pagination_class = None

    def get_serializer_class(self) -> type[serializers.BaseSerializer[Any]]:
        if self.action == "retrieve":
            return s.AppointmentDetailSerializer
        return s.AppointmentSerializer

    def get_queryset(self) -> QuerySet[Appointment]:
        queryset = Appointment.objects.select_related("client", "staff", "service")
        if self.action == "list":
            salon = SalonSettings.load()
            today = clock.now().astimezone(salon.tz).date()
            day = parse_date(self.request.query_params.get("date"), "date", today)
            try:
                days = max(1, min(int(self.request.query_params.get("days", "1")), 31))
            except ValueError as error:
                raise ValidationError({"days": "Use a whole number."}) from error
            window_start = day_bounds(day, salon.tz).start
            window_end = day_bounds(day + timedelta(days=days - 1), salon.tz).end
            queryset = queryset.filter(starts_at__gte=window_start, starts_at__lt=window_end)
            if staff_id := self.request.query_params.get("staff"):
                queryset = queryset.filter(staff_id=int_param(staff_id, "staff"))
            if wanted := self.request.query_params.get("status"):
                queryset = queryset.filter(status__in=wanted.split(","))
        return queryset.order_by("starts_at", "staff__display_name")

    def get_serializer_context(self) -> dict[str, Any]:
        context = dict(super().get_serializer_context())
        if self.action == "retrieve":
            appointment = self.get_object()
            context["actions"] = [
                a.name
                for a in lifecycle.available_actions(
                    appointment, staff_user(self.request), clock.now()
                )
            ]
        return context

    @extend_schema(request=s.BookSerializer, responses={201: s.AppointmentSerializer})
    def create(self, request: Request) -> Response:
        if not staff_user(request).is_front_desk:
            raise NotPermitted("forbidden", "Only the front desk can book appointments.")
        data = s.BookSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        appointment = booking.book(
            service=v["service"],
            staff=v.get("staff"),
            client=v["client"],
            start=v["starts_at"],
            now=clock.now(),
            source=Source.DESK,
            actor=staff_user(request),
            notes=v["notes"],
        )
        return Response(s.AppointmentSerializer(appointment).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=s.TransitionSerializer, responses=s.AppointmentSerializer)
    @action(detail=True, methods=["post"])
    def transition(self, request: Request, pk: str | None = None) -> Response:
        appointment = self.get_object()
        data = s.TransitionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        updated = lifecycle.transition(
            appointment.pk,
            data.validated_data["action"],
            now=clock.now(),
            actor=staff_user(request),
            reason=data.validated_data["reason"],
        )
        return Response(s.AppointmentSerializer(updated).data)

    @extend_schema(request=s.RescheduleSerializer, responses=s.AppointmentSerializer)
    @action(detail=True, methods=["post"])
    def reschedule(self, request: Request, pk: str | None = None) -> Response:
        appointment = self.get_object()
        data = s.RescheduleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        updated = booking.reschedule(
            appointment.pk,
            start=data.validated_data["starts_at"],
            staff=data.validated_data.get("staff"),
            now=clock.now(),
            actor=staff_user(request),
        )
        return Response(s.AppointmentSerializer(updated).data)


def _slots_response(request: Request, *, online: bool) -> Response:
    query = s.AvailabilityQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    v = query.validated_data
    service: Service = v["service"]
    if online and not (service.is_active and service.online_bookable):
        return Response([])
    slots = find_slots(service, v["date"], now=clock.now(), staff=v.get("staff"), online=online)
    return Response(s.SlotSerializer(slots, many=True).data)


@extend_schema(
    tags=["appointments"],
    parameters=[s.AvailabilityQuerySerializer],
    responses=s.SlotSerializer(many=True),
    summary="Free start times for a service on a date (front desk rules)",
)
@api_view(["GET"])
def availability(request: Request) -> Response:
    return _slots_response(request, online=False)


@extend_schema(
    tags=["insights"],
    responses=s.DueBackSerializer(many=True),
    parameters=[OpenApiParameter("window", int, description="Days ahead to include (0-30)")],
)
@api_view(["GET"])
@permission_classes([IsFrontDesk])
def due_back(request: Request) -> Response:
    salon = SalonSettings.load()
    now = clock.now()
    try:
        window = max(0, min(int(request.query_params.get("window", "7")), 30))
    except ValueError as error:
        raise ValidationError({"window": "Use a whole number."}) from error
    rows = insights.due_back(
        today=now.astimezone(salon.tz).date(), salon=salon, window_days=window, now=now
    )
    return Response(s.DueBackSerializer(rows, many=True).data)


@extend_schema(
    tags=["insights"],
    responses=s.ReportSerializer,
    parameters=[
        OpenApiParameter("from", OpenApiTypes.DATE),
        OpenApiParameter("to", OpenApiTypes.DATE),
    ],
)
@api_view(["GET"])
@permission_classes([IsOwner])
def team_report(request: Request) -> Response:
    salon = SalonSettings.load()
    today = clock.now().astimezone(salon.tz).date()
    start = parse_date(request.query_params.get("from"), "from", today - timedelta(days=27))
    end = parse_date(request.query_params.get("to"), "to", today)
    if end < start or (end - start).days > 366:
        raise ValidationError({"to": "Pick an end date after the start, at most a year apart."})
    staff = list(User.objects.filter(takes_bookings=True).order_by("display_name"))
    report = insights.team_report(start, end, salon, staff)
    return Response(s.ReportSerializer(report).data)


# ---------------------------------------------------------------------------------------------
# Public booking (no account)
# ---------------------------------------------------------------------------------------------


@extend_schema(
    tags=["public"],
    responses=inline_serializer(
        "PublicSalon",
        {
            "name": serializers.CharField(),
            "tagline": serializers.CharField(),
            "phone": serializers.CharField(),
            "address": serializers.CharField(),
            "timezone": serializers.CharField(),
            "currency": serializers.CharField(),
            "online_booking_enabled": serializers.BooleanField(),
            "booking_horizon_days": serializers.IntegerField(),
            "cancel_cutoff_hours": serializers.IntegerField(),
            "services": s.PublicServiceSerializer(many=True),
            "staff": s.PublicStaffSerializer(many=True),
        },
    ),
)
@api_view(["GET"])
@permission_classes([AllowAny])
@authentication_classes([])
def public_salon(request: Request) -> Response:
    salon = SalonSettings.load()
    services = Service.objects.filter(is_active=True, online_bookable=True)
    staff = User.objects.filter(is_active=True, takes_bookings=True).order_by("display_name")
    return Response(
        {
            "name": salon.name,
            "tagline": salon.tagline,
            "phone": salon.phone,
            "address": salon.address,
            "timezone": salon.timezone,
            "currency": salon.currency,
            "online_booking_enabled": salon.online_booking_enabled,
            "booking_horizon_days": salon.booking_horizon_days,
            "cancel_cutoff_hours": salon.cancel_cutoff_hours,
            "services": s.PublicServiceSerializer(services, many=True).data,
            "staff": s.PublicStaffSerializer(staff, many=True).data,
        }
    )


@extend_schema(
    tags=["public"],
    parameters=[s.AvailabilityQuerySerializer],
    responses=s.SlotSerializer(many=True),
    summary="Free start times under the online rules (notice, horizon)",
)
@api_view(["GET"])
@permission_classes([AllowAny])
@authentication_classes([])
def public_availability(request: Request) -> Response:
    return _slots_response(request, online=True)


def _public_appointment(appointment: Appointment) -> dict[str, Any]:
    salon = SalonSettings.load()
    can_change = appointment.status in ("booked", "confirmed") and clock.now() < (
        appointment.starts_at - timedelta(hours=salon.cancel_cutoff_hours)
    )
    return dict(s.PublicAppointmentSerializer(appointment, context={"can_change": can_change}).data)


class PublicBookingView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()  # no session: public bookings never act as a staff member
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "public_booking"

    @extend_schema(
        tags=["public"],
        request=s.PublicBookingSerializer,
        responses={201: s.PublicAppointmentSerializer},
    )
    def post(self, request: Request) -> Response:
        data = s.PublicBookingSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        client = booking.find_or_create_online_client(
            first_name=v["first_name"], last_name=v["last_name"], email=v["email"], phone=v["phone"]
        )
        appointment = booking.book(
            service=v["service"],
            staff=v.get("staff"),
            client=client,
            start=v["starts_at"],
            now=clock.now(),
            source=Source.ONLINE,
            client_note=v["note"],
        )
        return Response(_public_appointment(appointment), status=status.HTTP_201_CREATED)


class PublicManageView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()

    @extend_schema(tags=["public"], responses=s.PublicAppointmentSerializer)
    def get(self, request: Request, token: str) -> Response:
        appointment = get_object_or_404(Appointment, manage_token=token)
        return Response(_public_appointment(appointment))


@extend_schema(tags=["public"], request=None, responses=s.PublicAppointmentSerializer)
@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def public_cancel(request: Request, token: str) -> Response:
    appointment = get_object_or_404(Appointment, manage_token=token)
    updated = lifecycle.transition(
        appointment.pk, "cancel", now=clock.now(), by_client=True, reason="Cancelled online"
    )
    return Response(_public_appointment(updated))


@extend_schema(
    tags=["public"],
    request=s.RescheduleSerializer,
    responses=s.PublicAppointmentSerializer,
)
@api_view(["POST"])
@permission_classes([AllowAny])
@authentication_classes([])
def public_reschedule(request: Request, token: str) -> Response:
    appointment = get_object_or_404(Appointment, manage_token=token)
    data = s.RescheduleSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    updated = booking.reschedule(
        appointment.pk,
        start=data.validated_data["starts_at"],
        staff=data.validated_data.get("staff"),
        now=clock.now(),
        by_client=True,
    )
    return Response(_public_appointment(updated))
