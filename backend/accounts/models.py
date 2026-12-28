from __future__ import annotations

from typing import Any, ClassVar

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models.functions import Lower


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    RECEPTION = "reception", "Reception"
    STYLIST = "stylist", "Stylist"


class StaffManager(UserManager["User"]):
    """Users sign in with their email address; ``username`` mirrors it."""

    def create_user(  # type: ignore[override]
        self, email: str, password: str | None = None, **extra: Any
    ) -> User:
        email = self.normalize_email(email).lower()
        extra.setdefault("username", email)
        return super().create_user(email=email, password=password, **extra)

    def create_superuser(  # type: ignore[override]
        self, email: str, password: str | None = None, **extra: Any
    ) -> User:
        extra.setdefault("role", Role.OWNER)
        extra.setdefault("username", email.lower())
        return super().create_superuser(email=email.lower(), password=password, **extra)


class User(AbstractUser):
    """A member of the salon team.

    Everyone who signs in is staff. ``takes_bookings`` marks the people clients can book
    (stylists, and owners or receptionists who also work a chair).
    """

    email = models.EmailField("email address")
    display_name = models.CharField(max_length=60)
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.STYLIST)
    takes_bookings = models.BooleanField(default=True)
    color = models.CharField(max_length=7, default="#6d28d9")
    bio = models.CharField(max_length=200, blank=True)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["email"]

    objects = StaffManager()  # type: ignore[misc]

    class Meta:
        ordering = ("display_name",)
        constraints: ClassVar[list[Any]] = [
            models.UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
            models.CheckConstraint(
                condition=models.Q(role__in=Role.values), name="user_role_valid"
            ),
            models.CheckConstraint(
                condition=models.Q(color__regex=r"^#[0-9a-fA-F]{6}$"), name="user_color_hex"
            ),
        ]

    def __str__(self) -> str:
        return self.display_name or self.email

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER

    @property
    def is_front_desk(self) -> bool:
        """Owners and reception can manage every appointment and client."""
        return self.role in (Role.OWNER, Role.RECEPTION)
