"""Rota and skills changes for a team member."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from accounts.models import User

from ..models import StaffService, WorkingHours


@transaction.atomic
def replace_skills(staff: User, service_ids: list[int]) -> None:
    StaffService.objects.filter(staff=staff).exclude(service_id__in=service_ids).delete()
    existing = set(StaffService.objects.filter(staff=staff).values_list("service_id", flat=True))
    StaffService.objects.bulk_create(
        StaffService(staff=staff, service_id=sid) for sid in service_ids if sid not in existing
    )


@transaction.atomic
def replace_hours(staff: User, blocks: list[dict[str, Any]]) -> None:
    WorkingHours.objects.filter(staff=staff).delete()
    WorkingHours.objects.bulk_create(WorkingHours(staff=staff, **block) for block in blocks)
