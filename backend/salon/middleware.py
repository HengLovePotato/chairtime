from __future__ import annotations

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from .models import SalonSettings


class SalonTimezoneMiddleware:
    """Render every page in the salon's own time zone (storage stays UTC)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        salon = SalonSettings.load()
        request.salon = salon  # type: ignore[attr-defined]
        timezone.activate(salon.tz)
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()
