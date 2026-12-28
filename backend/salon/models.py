"""Domain model for one salon: services, who does them and when, clients and appointments.

Integrity rules that must hold even if application code has a bug live in the database as
CHECK, UNIQUE and EXCLUDE constraints (see docs/DATABASE.md).
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Any, ClassVar
from zoneinfo import ZoneInfo, available_timezones

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeBoundary, RangeOperators
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


def validate_timezone(value: str) -> None:
    if value not in available_timezones():
        raise ValidationError(f"{value!r} is not a known IANA time zone.")


class TsTzRange(models.Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class SalonSettings(models.Model):
    """Single row (id = 1) holding the salon's identity and booking policy."""

    name = models.CharField(max_length=80, default="My Salon")
    tagline = models.CharField(max_length=140, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=200, blank=True)
    timezone = models.CharField(max_length=64, default="UTC", validators=[validate_timezone])
    currency = models.CharField(max_length=3, default="USD")
    slot_step_minutes = models.PositiveSmallIntegerField(default=15)
    min_notice_minutes = models.PositiveIntegerField(default=120)
    booking_horizon_days = models.PositiveSmallIntegerField(default=60)
    cancel_cutoff_hours = models.PositiveSmallIntegerField(default=24)
    no_show_flag_threshold = models.PositiveSmallIntegerField(default=2)
    online_booking_enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "salon settings"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(condition=Q(id=1), name="salon_settings_singleton"),
            models.CheckConstraint(
                condition=Q(slot_step_minutes__in=[5, 10, 15, 20, 30, 60]),
                name="salon_settings_step_valid",
            ),
            models.CheckConstraint(
                condition=Q(booking_horizon_days__gte=1, booking_horizon_days__lte=365),
                name="salon_settings_horizon_range",
            ),
            models.CheckConstraint(
                condition=Q(min_notice_minutes__lte=10080), name="salon_settings_notice_range"
            ),
            models.CheckConstraint(
                condition=Q(cancel_cutoff_hours__lte=168), name="salon_settings_cutoff_range"
            ),
            models.CheckConstraint(
                condition=Q(no_show_flag_threshold__gte=1), name="salon_settings_flag_min"
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"), name="salon_settings_currency_iso"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def load(cls) -> SalonSettings:
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class Service(models.Model):
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=40, blank=True)
    description = models.CharField(max_length=240, blank=True)
    duration_minutes = models.PositiveSmallIntegerField()
    buffer_minutes = models.PositiveSmallIntegerField(
        default=0, help_text="Clean-up or processing time after the service; blocks the chair."
    )
    price = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))
    rebook_after_days = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Suggest a return visit this many days later."
    )
    online_bookable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "name")
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(Lower("name"), name="service_name_ci_unique"),
            models.CheckConstraint(
                condition=Q(duration_minutes__gte=5, duration_minutes__lte=480),
                name="service_duration_range",
            ),
            models.CheckConstraint(
                condition=Q(buffer_minutes__lte=120), name="service_buffer_range"
            ),
            models.CheckConstraint(condition=Q(price__gte=0), name="service_price_non_negative"),
            models.CheckConstraint(
                condition=Q(rebook_after_days__isnull=True)
                | Q(rebook_after_days__gte=1, rebook_after_days__lte=365),
                name="service_rebook_range",
            ),
        ]

    def __str__(self) -> str:
        return self.name


class StaffService(models.Model):
    """Which team member performs which service, optionally at their own pace."""

    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="skills"
    )
    service = models.ForeignKey(Service, on_delete=models.CASCADE, related_name="performers")
    duration_override = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(fields=["staff", "service"], name="staff_service_unique"),
            models.CheckConstraint(
                condition=Q(duration_override__isnull=True)
                | Q(duration_override__gte=5, duration_override__lte=480),
                name="staff_service_override_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff} · {self.service}"

    @property
    def duration(self) -> int:
        return self.duration_override or self.service.duration_minutes


class WorkingHours(models.Model):
    """A block of the weekly rota in salon local time. Several blocks a day model breaks."""

    WEEKDAYS: ClassVar[list[str]] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="working_hours"
    )
    weekday = models.PositiveSmallIntegerField(help_text="0 = Monday … 6 = Sunday")
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ("weekday", "start_time")
        verbose_name_plural = "working hours"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(condition=Q(weekday__lte=6), name="working_hours_weekday"),
            models.CheckConstraint(
                condition=Q(end_time__gt=models.F("start_time")), name="working_hours_order"
            ),
            models.UniqueConstraint(
                fields=["staff", "weekday", "start_time"], name="working_hours_unique_start"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.WEEKDAYS[self.weekday]} {self.start_time:%H:%M}-{self.end_time:%H:%M}"


class TimeOff(models.Model):
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="time_off"
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    reason = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ("starts_at",)
        verbose_name_plural = "time off"
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")), name="time_off_order"
            ),
        ]
        indexes: ClassVar[list[Any]] = [models.Index(fields=["staff", "starts_at"])]

    def __str__(self) -> str:
        return f"{self.staff} off {self.starts_at:%Y-%m-%d %H:%M}"


class Client(models.Model):
    first_name = models.CharField(max_length=60)
    last_name = models.CharField(max_length=60, blank=True)
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    notes = models.TextField(blank=True, help_text="Private notes: colour formulas, allergies.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("first_name", "last_name")
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(
                Lower("email"), condition=Q(email__isnull=False), name="client_email_ci_unique"
            ),
            models.CheckConstraint(condition=~Q(email=""), name="client_email_null_not_blank"),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(Lower("last_name"), Lower("first_name"), name="client_name_idx")
        ]

    def __str__(self) -> str:
        return self.full_name

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class AppointmentStatus(models.TextChoices):
    BOOKED = "booked", "Booked"
    CONFIRMED = "confirmed", "Confirmed"
    CHECKED_IN = "checked_in", "Checked in"
    IN_SERVICE = "in_service", "In service"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"
    NO_SHOW = "no_show", "No-show"


#: Statuses that still need the chair in the future.
ACTIVE_STATUSES = frozenset(
    {
        AppointmentStatus.BOOKED,
        AppointmentStatus.CONFIRMED,
        AppointmentStatus.CHECKED_IN,
        AppointmentStatus.IN_SERVICE,
    }
)
#: Statuses that occupy the stylist's time (enforced by the exclusion constraint).
BLOCKING_STATUSES = ACTIVE_STATUSES | {AppointmentStatus.COMPLETED}


class Source(models.TextChoices):
    DESK = "desk", "Front desk"
    ONLINE = "online", "Online"


def new_manage_token() -> str:
    return secrets.token_urlsafe(24)


class Appointment(models.Model):
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="appointments")
    staff = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments"
    )
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="appointments")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    blocked_until = models.DateTimeField(help_text="ends_at plus the service buffer.")
    status = models.CharField(
        max_length=12, choices=AppointmentStatus.choices, default=AppointmentStatus.BOOKED
    )
    source = models.CharField(max_length=8, choices=Source.choices, default=Source.DESK)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    notes = models.CharField(max_length=500, blank=True, help_text="Internal note")
    client_note = models.CharField(max_length=500, blank=True)
    manage_token = models.CharField(max_length=64, unique=True, default=new_manage_token)
    late_cancellation = models.BooleanField(default=False)
    cancel_reason = models.CharField(max_length=200, blank=True)
    status_changed_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="appointments_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("starts_at",)
        constraints: ClassVar[list[Any]] = [
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")), name="appointment_order"
            ),
            models.CheckConstraint(
                condition=Q(blocked_until__gte=models.F("ends_at")),
                name="appointment_buffer_after_end",
            ),
            models.CheckConstraint(
                condition=Q(status__in=AppointmentStatus.values), name="appointment_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(source__in=Source.values), name="appointment_source_valid"
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0), name="appointment_price_non_negative"
            ),
            models.CheckConstraint(
                condition=Q(late_cancellation=False) | Q(status=AppointmentStatus.CANCELLED),
                name="appointment_late_flag_only_when_cancelled",
            ),
            ExclusionConstraint(
                name="appointment_no_double_booking",
                expressions=[
                    ("staff", RangeOperators.EQUAL),
                    (
                        TsTzRange("starts_at", "blocked_until", RangeBoundary()),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(status__in=sorted(BLOCKING_STATUSES)),
                violation_error_message="That stylist is already booked at this time.",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["staff", "starts_at"]),
            models.Index(fields=["client", "starts_at"]),
            models.Index(fields=["status", "starts_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.service} for {self.client} at {self.starts_at:%Y-%m-%d %H:%M}"

    @property
    def duration_minutes(self) -> int:
        return int((self.ends_at - self.starts_at) / timedelta(minutes=1))

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES


class AppointmentEvent(models.Model):
    """Append-only history of what happened to an appointment and who did it."""

    appointment = models.ForeignKey(Appointment, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=20)
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    actor_label = models.CharField(max_length=80)
    detail = models.CharField(max_length=300, blank=True)
    at = models.DateTimeField()

    class Meta:
        ordering = ("at", "id")
        indexes: ClassVar[list[Any]] = [models.Index(fields=["appointment", "at"])]

    def __str__(self) -> str:
        return f"{self.kind} by {self.actor_label}"
