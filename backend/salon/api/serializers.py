from __future__ import annotations

import itertools
from typing import Any

from rest_framework import serializers

from accounts.models import Role, User

from ..models import (
    Appointment,
    AppointmentEvent,
    AppointmentStatus,
    Client,
    SalonSettings,
    Service,
    TimeOff,
    WorkingHours,
)

# ---------------------------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------------------------


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, write_only=True)


class MeSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "display_name", "role", "takes_bookings", "color")
        read_only_fields = fields


class StaffSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=10)
    service_ids = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "display_name",
            "role",
            "takes_bookings",
            "color",
            "bio",
            "is_active",
            "password",
            "service_ids",
        )

    def get_service_ids(self, obj: User) -> list[int]:
        return sorted(obj.skills.values_list("service_id", flat=True))

    def validate_email(self, value: str) -> str:
        value = value.lower()
        clash = User.objects.filter(email__iexact=value)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("Someone on the team already uses this email.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "Set a password for the new account."})
        instance = self.instance
        if (
            instance is not None
            and instance.role == Role.OWNER
            and (attrs.get("role", Role.OWNER) != Role.OWNER or attrs.get("is_active") is False)
            and User.objects.filter(role=Role.OWNER, is_active=True).exclude(pk=instance.pk).count()
            == 0
        ):
            raise serializers.ValidationError("The salon needs at least one active owner.")
        return attrs

    def create(self, validated: dict[str, Any]) -> User:
        password = validated.pop("password")
        return User.objects.create_user(password=password, **validated)

    def update(self, instance: User, validated: dict[str, Any]) -> User:
        password = validated.pop("password", None)
        for key, value in validated.items():
            setattr(instance, key, value)
        if "email" in validated:
            instance.username = validated["email"]
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class WorkingHoursSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkingHours
        fields = ("weekday", "start_time", "end_time")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError("End time must be after start time.")
        if attrs["weekday"] > 6:
            raise serializers.ValidationError("Weekday is 0 (Monday) to 6 (Sunday).")
        return attrs


class WeeklyHoursSerializer(serializers.Serializer):
    blocks = WorkingHoursSerializer(many=True)

    def validate_blocks(self, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_day: dict[int, list[dict[str, Any]]] = {}
        for block in blocks:
            by_day.setdefault(block["weekday"], []).append(block)
        for day_blocks in by_day.values():
            day_blocks.sort(key=lambda b: b["start_time"])
            for a, b in itertools.pairwise(day_blocks):
                if b["start_time"] < a["end_time"]:
                    raise serializers.ValidationError(
                        f"Blocks on {WorkingHours.WEEKDAYS[a['weekday']]} overlap."
                    )
        return blocks


class StaffSkillsSerializer(serializers.Serializer):
    service_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=True)

    def validate_service_ids(self, ids: list[int]) -> list[int]:
        found = set(Service.objects.filter(pk__in=ids).values_list("pk", flat=True))
        missing = sorted(set(ids) - found)
        if missing:
            raise serializers.ValidationError(f"Unknown service ids: {missing}")
        return sorted(set(ids))


class TimeOffSerializer(serializers.ModelSerializer):
    class Meta:
        model = TimeOff
        fields = ("id", "staff", "starts_at", "ends_at", "reason")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        starts = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if starts and ends and ends <= starts:
            raise serializers.ValidationError("Time off must end after it starts.")
        return attrs


# ---------------------------------------------------------------------------------------------
# Salon
# ---------------------------------------------------------------------------------------------


class SalonSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalonSettings
        exclude = ("id",)

    def validate_slot_step_minutes(self, value: int) -> int:
        if value not in (5, 10, 15, 20, 30, 60):
            raise serializers.ValidationError("Choose 5, 10, 15, 20, 30 or 60 minutes.")
        return value

    def validate_currency(self, value: str) -> str:
        value = value.upper()
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError("Use a three-letter ISO currency code.")
        return value


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = (
            "id",
            "name",
            "category",
            "description",
            "duration_minutes",
            "buffer_minutes",
            "price",
            "rebook_after_days",
            "online_bookable",
            "is_active",
            "sort_order",
        )
        extra_kwargs = {
            "duration_minutes": {"min_value": 5, "max_value": 480},
            "buffer_minutes": {"min_value": 0, "max_value": 120},
            "price": {"min_value": 0},
            "rebook_after_days": {"min_value": 1, "max_value": 365},
        }

    def validate_name(self, value: str) -> str:
        clash = Service.objects.filter(name__iexact=value.strip())
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("A service with this name already exists.")
        return value.strip()


class PublicServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = ("id", "name", "category", "description", "duration_minutes", "price")


class PublicStaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "display_name", "bio", "color")


class ClientSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)

    class Meta:
        model = Client
        fields: tuple[str, ...] = (
            "id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "notes",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("created_at", "updated_at")

    def validate_email(self, value: str | None) -> str | None:
        if not value:
            return None
        value = value.strip().lower()
        clash = Client.objects.filter(email__iexact=value)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("Another client already uses this email.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        email = attrs.get("email", getattr(self.instance, "email", None))
        phone = attrs.get("phone", getattr(self.instance, "phone", ""))
        if not email and not phone:
            raise serializers.ValidationError("Add an email address or a phone number.")
        return attrs


class ClientStandingSerializer(serializers.Serializer):
    completed_visits = serializers.IntegerField()
    no_shows = serializers.IntegerField()
    late_cancellations = serializers.IntegerField()
    flagged = serializers.BooleanField()


class ClientDetailSerializer(ClientSerializer):
    standing = serializers.SerializerMethodField()

    class Meta(ClientSerializer.Meta):
        fields = (*ClientSerializer.Meta.fields, "standing")

    def get_standing(self, obj: Client) -> dict[str, Any]:
        return self.context["standing"]


# ---------------------------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------------------------


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppointmentEvent
        fields = ("kind", "from_status", "to_status", "actor_label", "detail", "at")


class AppointmentSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.full_name", read_only=True)
    staff_name = serializers.CharField(source="staff.display_name", read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)
    status = serializers.ChoiceField(choices=AppointmentStatus.choices, read_only=True)

    class Meta:
        model = Appointment
        fields: tuple[str, ...] = (
            "id",
            "client",
            "client_name",
            "staff",
            "staff_name",
            "service",
            "service_name",
            "starts_at",
            "ends_at",
            "blocked_until",
            "status",
            "source",
            "price",
            "notes",
            "client_note",
            "late_cancellation",
            "cancel_reason",
            "created_at",
        )
        read_only_fields = fields


class AppointmentDetailSerializer(AppointmentSerializer):
    events = EventSerializer(many=True, read_only=True)
    actions = serializers.SerializerMethodField()

    class Meta(AppointmentSerializer.Meta):
        fields = (*AppointmentSerializer.Meta.fields, "events", "actions")
        read_only_fields = fields

    def get_actions(self, obj: Appointment) -> list[str]:
        return self.context.get("actions", [])


class BookSerializer(serializers.Serializer):
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all())
    staff = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), required=False, allow_null=True
    )
    client = serializers.PrimaryKeyRelatedField(queryset=Client.objects.all())
    starts_at = serializers.DateTimeField()
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500, default="")


class TransitionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(
        choices=["confirm", "check_in", "start", "complete", "cancel", "no_show", "reinstate"]
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class RescheduleSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    staff = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), required=False, allow_null=True
    )


class AvailabilityQuerySerializer(serializers.Serializer):
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all())
    date = serializers.DateField()
    staff = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True), required=False, allow_null=True
    )


class SlotSerializer(serializers.Serializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    staff_ids = serializers.ListField(child=serializers.IntegerField())


class PublicBookingSerializer(serializers.Serializer):
    service = serializers.PrimaryKeyRelatedField(
        queryset=Service.objects.filter(is_active=True, online_bookable=True)
    )
    staff = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(is_active=True, takes_bookings=True),
        required=False,
        allow_null=True,
    )
    starts_at = serializers.DateTimeField()
    first_name = serializers.CharField(max_length=60)
    last_name = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=30)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PublicAppointmentSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source="service.name", read_only=True)
    staff_name = serializers.CharField(source="staff.display_name", read_only=True)
    client_first_name = serializers.CharField(source="client.first_name", read_only=True)
    can_change = serializers.SerializerMethodField()

    class Meta:
        model = Appointment
        fields = (
            "manage_token",
            "service",
            "service_name",
            "staff",
            "staff_name",
            "client_first_name",
            "starts_at",
            "ends_at",
            "status",
            "price",
            "can_change",
        )
        read_only_fields = fields

    def get_can_change(self, obj: Appointment) -> bool:
        return bool(self.context.get("can_change", False))


class DueBackSerializer(serializers.Serializer):
    client_id = serializers.IntegerField(source="client.pk")
    client_name = serializers.CharField(source="client.full_name")
    phone = serializers.CharField(source="client.phone")
    email = serializers.CharField(source="client.email", allow_null=True)
    service_name = serializers.CharField()
    stylist = serializers.CharField()
    last_visit = serializers.DateField()
    due_on = serializers.DateField()


class StaffReportSerializer(serializers.Serializer):
    staff_id = serializers.IntegerField(source="staff.pk", allow_null=True)
    staff_name = serializers.CharField(source="staff.display_name")
    working_minutes = serializers.IntegerField()
    booked_minutes = serializers.IntegerField()
    utilisation = serializers.IntegerField()
    completed = serializers.IntegerField()
    no_shows = serializers.IntegerField()
    no_show_rate = serializers.IntegerField()
    cancellations = serializers.IntegerField()
    late_cancellations = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=12, decimal_places=2)


class ReportSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    rows = StaffReportSerializer(many=True)
    totals = StaffReportSerializer()
    services = serializers.SerializerMethodField()

    def get_services(self, obj: Any) -> list[dict[str, Any]]:
        return [
            {"name": name, "completed": count, "revenue": f"{revenue:.2f}"}
            for name, count, revenue in obj.services
        ]
