from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django import template
from django.contrib.messages.storage.base import Message
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import SafeString

from ..models import AppointmentStatus, SalonSettings

register = template.Library()

STATUS_LABELS = dict(AppointmentStatus.choices)


@register.filter
def money(value: Decimal | int | float | str | None, salon: SalonSettings | None = None) -> str:
    """``120`` -> ``MYR 120.00`` (currency from the salon settings)."""
    if value in (None, ""):
        return ""
    currency = salon.currency if salon is not None else SalonSettings.load().currency
    return f"{currency} {Decimal(str(value)):,.2f}"


@register.filter
def minutes(value: int | None) -> str:
    """``75`` -> ``1 h 15 min``."""
    if value is None:
        return ""
    hours, mins = divmod(int(value), 60)
    if hours and mins:
        return f"{hours} h {mins} min"
    if hours:
        return f"{hours} h"
    return f"{mins} min"


@register.filter
def hours(value: int | None) -> str:
    """Minutes as decimal hours: ``90`` -> ``1.5 h``."""
    if not value:
        return "0 h"
    return f"{value / 60:.1f}".rstrip("0").rstrip(".") + " h"


@register.filter
def status_label(value: str) -> str:
    return str(STATUS_LABELS.get(value, value))


@register.simple_tag
def status_badge(status: str) -> SafeString:
    return format_html(
        '<span class="badge border status-{}" data-status="{}">{}</span>',
        status,
        status,
        STATUS_LABELS.get(status, status),
    )


@register.filter
def local(value: datetime | None, fmt: str = "%a %-d %b, %H:%M") -> str:
    if value is None:
        return ""
    return timezone.localtime(value).strftime(fmt)


@register.filter
def iso(value: datetime | date) -> str:
    return value.isoformat()


@register.filter
def get_item(mapping: dict[Any, Any], key: Any) -> Any:
    return mapping.get(key)


@register.simple_tag
def messages_json(messages: list[Message]) -> str:
    levels = {"success": "success", "error": "error", "warning": "error", "info": "info"}
    return json.dumps(
        [{"message": str(m), "level": levels.get(m.level_tag, "info")} for m in messages],
        ensure_ascii=False,
    )


@register.simple_tag(takes_context=True)
def nav_current(context: template.Context, *names: str) -> str:
    match = getattr(context.get("request"), "resolver_match", None)
    return 'aria-current="page"' if match is not None and match.url_name in names else ""
