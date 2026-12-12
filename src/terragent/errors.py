"""Errors. Every error extends `TerragentError`; none contains the API key."""

from __future__ import annotations

from typing import Any

from .types import ErrorDetail

_PLAN_LIMIT_KINDS = ("ACTIONS_PER_MONTH", "AGENTS", "API_KEYS")
_PLAN_IDS = ("FREE", "PRO", "BUSINESS")


class TerragentError(Exception):
    """Base class of everything the SDK raises."""

    #: Set on errors raised while proposing, so the proposal can be repeated safely.
    idempotency_key: str | None
    #: The server's request id. None when no response was received.
    request_id: str | None

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.idempotency_key = None
        self.request_id = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": type(self).__name__, "message": str(self)}
        out["requestId"] = self.request_id
        if self.idempotency_key is not None:
            out["idempotencyKey"] = self.idempotency_key
        return out


class TerragentInputError(TerragentError):
    """An argument was rejected before anything was sent."""


class TerragentApiError(TerragentError):
    """The API answered with an error."""

    def __init__(
        self,
        message: str,
        *,
        status: int,
        code: str,
        server_code: str | None = None,
        request_id: str | None = None,
        details: list[ErrorDetail] | None = None,
        retryable: bool = False,
        retry_after_seconds: float | None = None,
        method: str = "",
        path: str = "",
        raw_body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.server_code = server_code
        self.request_id = request_id
        self.details: list[ErrorDetail] = details or []
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.method = method
        self.path = path
        self.raw_body = raw_body

    def to_dict(self) -> dict[str, Any]:
        return {
            **super().to_dict(),
            "status": self.status,
            "code": self.code,
            "serverCode": self.server_code,
            "details": self.details,
            "retryable": self.retryable,
            "retryAfterSeconds": self.retry_after_seconds,
            "method": self.method,
            "path": self.path,
        }


class TerragentAuthenticationError(TerragentApiError):
    """UNAUTHENTICATED: the API did not accept the key."""


class TerragentInsufficientScopeError(TerragentApiError):
    """INSUFFICIENT_SCOPE: the key lacks the scope the call needs."""


class TerragentValidationError(TerragentApiError):
    """VALIDATION_FAILED: see `details`."""


class TerragentRateLimitError(TerragentApiError):
    """RATE_LIMITED: see `retry_after_seconds`."""


class TerragentIdempotencyKeyReusedError(TerragentApiError):
    """IDEMPOTENCY_KEY_REUSED: the key was used for a different proposal."""


class TerragentNotFoundError(TerragentApiError):
    """NOT_FOUND: no such resource, or it belongs to someone else."""


def _detail_value(details: list[ErrorDetail], path: str) -> str | None:
    for entry in details:
        if entry["path"] == path:
            return entry["message"]
    return None


def _whole_number(value: str | None) -> int | None:
    if value is None or not (value.isascii() and value.isdigit()) or len(value) > 15:
        return None
    return int(value)


class TerragentPlanLimitError(TerragentApiError):
    """PLAN_LIMIT_REACHED (HTTP 402): the account's plan does not allow it."""

    def __init__(self, message: str, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        d = self.details
        limit = _detail_value(d, "limit")
        plan = _detail_value(d, "plan")
        self.limit: str | None = limit if limit in _PLAN_LIMIT_KINDS else None
        self.plan: str | None = plan if plan in _PLAN_IDS else None
        self.allowed = _whole_number(_detail_value(d, "allowed"))
        self.used = _whole_number(_detail_value(d, "used"))
        self.period_end = _detail_value(d, "periodEnd")
        self.upgrade_url = _detail_value(d, "upgradeUrl")

    def to_dict(self) -> dict[str, Any]:
        return {
            **super().to_dict(),
            "limit": self.limit,
            "plan": self.plan,
            "allowed": self.allowed,
            "used": self.used,
            "periodEnd": self.period_end,
            "upgradeUrl": self.upgrade_url,
        }


class TerragentConnectionError(TerragentError):
    """No response was received."""

    def __init__(self, message: str, *, method: str = "", path: str = "") -> None:
        super().__init__(message)
        self.method = method
        self.path = path


class TerragentTimeoutError(TerragentConnectionError):
    """No response within the timeout."""

    def __init__(
        self, message: str, *, method: str = "", path: str = "", timeout: float = 0.0
    ) -> None:
        super().__init__(message, method=method, path=path)
        self.timeout = timeout


_CLASS_BY_CODE: dict[str, type[TerragentApiError]] = {
    "UNAUTHENTICATED": TerragentAuthenticationError,
    "INSUFFICIENT_SCOPE": TerragentInsufficientScopeError,
    "VALIDATION_FAILED": TerragentValidationError,
    "RATE_LIMITED": TerragentRateLimitError,
    "IDEMPOTENCY_KEY_REUSED": TerragentIdempotencyKeyReusedError,
    "NOT_FOUND": TerragentNotFoundError,
    "PLAN_LIMIT_REACHED": TerragentPlanLimitError,
}


def create_api_error(message: str, **kwargs: Any) -> TerragentApiError:
    """Build the most specific error class for `code`."""
    return _CLASS_BY_CODE.get(kwargs["code"], TerragentApiError)(message, **kwargs)


def is_terragent_error(value: object) -> bool:
    return isinstance(value, TerragentError)


def is_terragent_api_error(value: object, code: str | None = None) -> bool:
    return isinstance(value, TerragentApiError) and (code is None or value.code == code)
