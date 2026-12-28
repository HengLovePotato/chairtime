from __future__ import annotations

from typing import Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request


class IsFrontDesk(BasePermission):
    """Owner or reception."""

    message = "Only the owner or reception can do this."

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_front_desk)


class IsOwner(BasePermission):
    message = "Only the salon owner can do this."

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_owner)


class ReadAnyWriteFrontDesk(BasePermission):
    """Any signed-in team member can read; only the front desk can change."""

    message = "Only the owner or reception can change this."

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return request.method in SAFE_METHODS or user.is_front_desk


class ReadAnyWriteOwner(BasePermission):
    message = "Only the salon owner can change this."

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        return request.method in SAFE_METHODS or user.is_owner
