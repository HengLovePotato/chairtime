from __future__ import annotations


class DomainError(Exception):
    """A business rule said no. ``code`` is stable and machine-readable."""

    http_status = 409

    def __init__(self, code: str, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        if http_status is not None:
            self.http_status = http_status


class SlotUnavailable(DomainError):
    """The requested time can't be booked (taken, outside hours, too soon…)."""


class TransitionNotAllowed(DomainError):
    """The appointment's current status (or the clock) doesn't allow this action."""


class NotPermitted(DomainError):
    http_status = 403
