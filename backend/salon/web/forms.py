from __future__ import annotations

from typing import Any

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password

from accounts.models import Role, User

from ..models import Client, SalonSettings, Service, TimeOff, WorkingHours


class EmailLoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(
            attrs={"autofocus": True, "autocomplete": "email", "class": "input"}
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "class": "input"}),
    )
    error_messages = {
        "invalid_login": "Email or password is wrong.",
        "inactive": "This account has been switched off.",
    }


class StyledModelForm(forms.ModelForm):
    """Adds the design system classes to every widget."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "size-4 rounded border-line text-plum-600")
            else:
                widget.attrs.setdefault("class", "input")


class ClientForm(StyledModelForm):
    class Meta:
        model = Client
        fields = ("first_name", "last_name", "phone", "email", "notes")
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_email(self) -> str | None:
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if not email:
            return None
        clash = Client.objects.filter(email__iexact=email)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("Another client already uses this email.")
        return email

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if not data.get("email") and not data.get("phone"):
            raise forms.ValidationError("Add a phone number or an email address.")
        return data


class NotesForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = ("notes",)
        widgets = {"notes": forms.Textarea(attrs={"rows": 5, "class": "input"})}


class ServiceForm(StyledModelForm):
    class Meta:
        model = Service
        fields = (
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
        labels = {
            "duration_minutes": "Duration (minutes)",
            "buffer_minutes": "Buffer after (minutes)",
            "rebook_after_days": "Suggest rebooking after (days)",
            "online_bookable": "Clients can book this online",
            "is_active": "Offered",
        }

    def clean_name(self) -> str:
        name = self.cleaned_data["name"].strip()
        clash = Service.objects.filter(name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("A service with this name already exists.")
        return name

    def clean_duration_minutes(self) -> int:
        value = self.cleaned_data["duration_minutes"]
        if not 5 <= value <= 480:
            raise forms.ValidationError("Between 5 minutes and 8 hours.")
        return value

    def clean_buffer_minutes(self) -> int:
        value = self.cleaned_data["buffer_minutes"]
        if value > 120:
            raise forms.ValidationError("At most 120 minutes.")
        return value


class SettingsForm(StyledModelForm):
    class Meta:
        model = SalonSettings
        fields = (
            "name",
            "tagline",
            "phone",
            "address",
            "timezone",
            "currency",
            "slot_step_minutes",
            "min_notice_minutes",
            "booking_horizon_days",
            "cancel_cutoff_hours",
            "no_show_flag_threshold",
            "online_booking_enabled",
        )
        labels = {
            "slot_step_minutes": "Booking grid (minutes)",
            "min_notice_minutes": "Minimum notice for online bookings (minutes)",
            "booking_horizon_days": "Online bookings open this many days ahead",
            "cancel_cutoff_hours": "Clients can cancel or move online until (hours before)",
            "no_show_flag_threshold": "Flag clients after this many no-shows in a year",
        }
        widgets = {
            "slot_step_minutes": forms.Select(
                choices=[(m, f"{m} minutes") for m in (5, 10, 15, 20, 30, 60)]
            )
        }

    def clean_currency(self) -> str:
        value = self.cleaned_data["currency"].strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise forms.ValidationError("Use a three-letter ISO code such as MYR or GBP.")
        return value

    def clean_booking_horizon_days(self) -> int:
        value = self.cleaned_data["booking_horizon_days"]
        if not 1 <= value <= 365:
            raise forms.ValidationError("Between 1 and 365 days.")
        return value

    def clean_cancel_cutoff_hours(self) -> int:
        value = self.cleaned_data["cancel_cutoff_hours"]
        if value > 168:
            raise forms.ValidationError("At most a week (168 hours).")
        return value

    def clean_min_notice_minutes(self) -> int:
        value = self.cleaned_data["min_notice_minutes"]
        if value > 10080:
            raise forms.ValidationError("At most a week (10080 minutes).")
        return value

    def clean_no_show_flag_threshold(self) -> int:
        value = self.cleaned_data["no_show_flag_threshold"]
        if value < 1:
            raise forms.ValidationError("At least 1.")
        return value


class StaffForm(StyledModelForm):
    new_password = forms.CharField(
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Leave blank to keep the current password.",
    )

    class Meta:
        model = User
        fields = ("display_name", "email", "role", "takes_bookings", "color", "bio", "is_active")
        labels = {
            "takes_bookings": "Clients can book this person",
            "is_active": "Can sign in",
            "color": "Calendar colour",
        }
        widgets = {"color": forms.TextInput(attrs={"type": "color"})}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["display_name"].required = True
        if not self.instance.pk:
            self.fields["new_password"].required = True
            self.fields["new_password"].help_text = "At least 10 characters."
            self.fields["new_password"].label = "Password"

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        clash = User.objects.filter(email__iexact=email)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("Someone on the team already uses this email.")
        return email

    def clean_new_password(self) -> str:
        password = self.cleaned_data.get("new_password") or ""
        if password:
            validate_password(password, self.instance if self.instance.pk else None)
        return password

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        instance = self.instance
        if (
            instance.pk
            and instance.role == Role.OWNER
            and (data.get("role") != Role.OWNER or not data.get("is_active"))
            and not User.objects.filter(role=Role.OWNER, is_active=True)
            .exclude(pk=instance.pk)
            .exists()
        ):
            raise forms.ValidationError("The salon needs at least one active owner.")
        return data

    def save(self, commit: bool = True) -> User:
        user: User = super().save(commit=False)
        user.username = user.email
        if self.cleaned_data.get("new_password"):
            user.set_password(self.cleaned_data["new_password"])
        if commit:
            user.save()
        return user


class TimeOffForm(StyledModelForm):
    class Meta:
        model = TimeOff
        fields = ("starts_at", "ends_at", "reason")
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }
        labels = {"starts_at": "From", "ends_at": "Until"}

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        if data.get("starts_at") and data.get("ends_at") and data["ends_at"] <= data["starts_at"]:
            raise forms.ValidationError("Time off must end after it starts.")
        return data


def parse_hours(post: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Read the weekly rota grid (``d{weekday}_{n}_start`` / ``_end`` fields)."""
    blocks: list[dict[str, Any]] = []
    errors: list[str] = []
    field = forms.TimeField()
    for weekday, name in enumerate(WorkingHours.WEEKDAYS):
        day_blocks = []
        for n in (1, 2):
            raw_start = (post.get(f"d{weekday}_{n}_start") or "").strip()
            raw_end = (post.get(f"d{weekday}_{n}_end") or "").strip()
            if not raw_start and not raw_end:
                continue
            try:
                start, end = field.clean(raw_start), field.clean(raw_end)
            except forms.ValidationError:
                errors.append(f"{name}: enter both a start and an end time.")
                continue
            if end <= start:
                errors.append(f"{name}: the end must be after the start.")
                continue
            day_blocks.append({"weekday": weekday, "start_time": start, "end_time": end})
        day_blocks.sort(key=lambda b: b["start_time"])
        if len(day_blocks) == 2 and day_blocks[1]["start_time"] < day_blocks[0]["end_time"]:
            errors.append(f"{name}: the two blocks overlap.")
        blocks.extend(day_blocks)
    return blocks, errors
