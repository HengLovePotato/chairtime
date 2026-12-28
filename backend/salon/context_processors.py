from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from .models import SalonSettings


def salon(request: HttpRequest) -> dict[str, Any]:
    """Expose the salon settings to every template as ``salon``."""
    return {"salon": SalonSettings.load()}
