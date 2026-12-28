"""One place to read the time, so tests can freeze it (time-machine) and code stays honest."""

from __future__ import annotations

from datetime import datetime

from django.utils import timezone


def now() -> datetime:
    return timezone.now()
