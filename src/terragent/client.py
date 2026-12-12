"""The synchronous `Terragent` and asynchronous `AsyncTerragent` clients."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from . import _transport as _t
from ._transport import AsyncTransport, SyncTransport, _Core
from ._version import SDK_VERSION
from .errors import TerragentError, TerragentInputError
from .proposals import (
    assert_id,
    assert_idempotency_key,
    build_create_action_body,
    generate_idempotency_key,
)
from .types import (
    ACTION_STATUSES,
    TERMINAL_ACTION_STATUSES,
    Action,
    ActionDetail,
    ActionProposal,
    Agent,
    HealthResponse,
    ItemList,
    MetaResponse,
    Page,
    ProposeActionResult,
)

_OUTCOME_BY_STATUS: dict[str, str] = {
    "DRAFT": "in_progress",
    "PROPOSED": "in_progress",
    "VALIDATING": "in_progress",
    "SIMULATING": "in_progress",
    "AWAITING_APPROVAL": "awaiting_approval",
    "APPROVED": "in_progress",
    "READY_TO_SIGN": "in_progress",
    "SIGNING": "in_progress",
    "SUBMITTED": "in_progress",
    "PENDING_CONFIRMATION": "in_progress",
    "BLOCKED": "blocked",
    "CONFIRMED": "confirmed",
    "FAILED": "failed",
    "EXPIRED": "expired",
    "CANCELLED": "cancelled",
    "REJECTED": "rejected",
    "REVOKED": "revoked",
}

DEFAULT_WAIT_TIMEOUT = 60.0
DEFAULT_POLL_INTERVAL = 2.0
MIN_POLL_INTERVAL = 0.1


def is_terminal_status(status: str) -> bool:
    """True for a status an action never leaves."""
    return status in TERMINAL_ACTION_STATUSES


@dataclass(frozen=True)
class WaitForResult:
    """What `wait_for` stopped on.

    ``outcome`` is one of ``blocked``, ``awaiting_approval``, ``confirmed``, ``failed``,
    ``rejected``, ``expired``, ``cancelled``, ``revoked``, ``in_progress`` (``until`` matched
    while the action is still moving) or ``timed_out``. ``action`` is the last state read.
    """

    outcome: str
    action: ActionDetail


def _has_items(body: dict[str, Any]) -> bool:
    return isinstance(body.get("items"), list)


def _has_id(body: dict[str, Any]) -> bool:
    return isinstance(body.get("id"), str)


def _is_action_like(value: object) -> bool:
    return isinstance(value, dict) and isinstance(value.get("id"), str) and isinstance(
        value.get("status"), str
    )


def _check_proposed(body: dict[str, Any]) -> bool:
    return _is_action_like(body.get("action"))


def _check_meta(body: dict[str, Any]) -> bool:
    return isinstance(body.get("chains"), list) and isinstance(body.get("assets"), list)


def _check_health(body: dict[str, Any]) -> bool:
    return isinstance(body.get("status"), str)


def _register_body(name: object, wallet_id: object, description: object) -> dict[str, Any]:
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 60:
        raise TerragentInputError("name must be a string of 2 to 60 characters.")
    if not isinstance(wallet_id, str) or wallet_id == "":
        raise TerragentInputError("wallet_id must be the id of one of the user's wallets.")
    if description is not None and not isinstance(description, str):
        raise TerragentInputError("description must be a string when it is given.")
    body: dict[str, Any] = {"name": name}
    if description is not None:
        body["description"] = description
    # An agent registered with an API key is always EXTERNAL.
    body["agentType"] = "EXTERNAL"
    body["walletId"] = wallet_id
    return body


def _list_query(
    agent_id: object, status: object, limit: object, cursor: object
) -> dict[str, str | None]:
    if agent_id is not None and (not isinstance(agent_id, str) or agent_id == ""):
        raise TerragentInputError("agent_id must be a non-empty string.")
    if status is not None and status not in ACTION_STATUSES:
        raise TerragentInputError(f"status must be one of: {', '.join(ACTION_STATUSES)}.")
    if limit is not None and (
        not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100
    ):
        raise TerragentInputError("limit must be an integer from 1 to 100.")
    if cursor is not None and (not isinstance(cursor, str) or cursor == ""):
        raise TerragentInputError("cursor must be the nextCursor string of the previous page.")
    return {
        "agentId": agent_id,  # type: ignore[dict-item]
        "status": status,  # type: ignore[dict-item]
        "limit": None if limit is None else str(limit),
        "cursor": cursor,  # type: ignore[dict-item]
    }


def _wait_settings(
    id: str,
    until: object,
    timeout: object,
    poll_interval: object,
) -> tuple[float, float, Callable[[ActionDetail], bool]]:
    assert_id(id, "id")
    for value, field in ((timeout, "timeout"), (poll_interval, "poll_interval")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise TerragentInputError(f"{field} must be a number of seconds.")
    if timeout < 0:  # type: ignore[operator]
        raise TerragentInputError("timeout must be a non-negative number of seconds.")
    if poll_interval < MIN_POLL_INTERVAL:  # type: ignore[operator]
        raise TerragentInputError(f"poll_interval must be at least {MIN_POLL_INTERVAL} seconds.")
    matches: Callable[[ActionDetail], bool]
    if until is None:
        matches = lambda _action: False  # noqa: E731
    elif callable(until):
        matches = until  # type: ignore[assignment]
    else:
        wanted = [until] if isinstance(until, str) else until
        if not isinstance(wanted, (list, tuple, set, frozenset)) or any(
            s not in ACTION_STATUSES for s in wanted
        ):
            raise TerragentInputError(
                "until must be a status, a list of statuses or a function. "
                f"Statuses: {', '.join(ACTION_STATUSES)}."
            )
        matches = lambda action: action["status"] in wanted  # noqa: E731
    return float(timeout), float(poll_interval), matches  # type: ignore[arg-type]


def _stopped(action: ActionDetail, matches: Callable[[ActionDetail], bool]) -> WaitForResult | None:
    if is_terminal_status(action["status"]) or matches(action):
        # A status this SDK version does not know is reported as still moving.
        return WaitForResult(_OUTCOME_BY_STATUS.get(action["status"], "in_progress"), action)
    return None


def _propose_key(idempotency_key: str | None) -> str:
    return generate_idempotency_key() if idempotency_key is None else assert_idempotency_key(idempotency_key)


def _propose_result(response: dict[str, Any], key: str) -> ProposeActionResult:
    return {
        "action": response["action"],
        "idempotentReplay": response.get("idempotentReplay") is True,
        "idempotencyKey": key,
    }


def _same_cursor() -> TerragentError:
    return TerragentError(
        "The Terragent API returned the same cursor twice. Stopped, because following it "
        "would never end."
    )


def _redacted_repr(cls: str, core: _Core) -> str:
    return f"{cls}(base_url={core.base_url!r}, api_key='{core.key_prefix}_[redacted]')"


def _info(core: _Core) -> dict[str, Any]:
    return {
        "baseUrl": core.base_url,
        "apiKey": f"{core.key_prefix}_[redacted]",
        "timeout": core.timeout,
        "maxRetries": core.max_retries,
    }


# ---------------------------------------------------------------------------
# Synchronous client
# ---------------------------------------------------------------------------


class AgentsResource:
    def __init__(self, transport: SyncTransport) -> None:
        self._t = transport

    def register(
        self,
        *,
        name: str,
        wallet_id: str,
        description: str | None = None,
        request_timeout: float | None = None,
    ) -> Agent:
        """Register an agent (always EXTERNAL). Never retried automatically."""
        return self._t.request(  # type: ignore[return-value]
            "POST", "/v1/agents", auth=True, body=_register_body(name, wallet_id, description),
            timeout=request_timeout, check=_has_id,
        )  # fmt: skip

    def list(self, *, request_timeout: float | None = None) -> ItemList:
        return self._t.request(  # type: ignore[return-value]
            "GET", "/v1/agents", auth=True, timeout=request_timeout, check=_has_items
        )

    def get(self, id: str, *, request_timeout: float | None = None) -> Agent:
        return self._t.request(  # type: ignore[return-value]
            "GET", f"/v1/agents/{assert_id(id, 'id')}", auth=True,
            timeout=request_timeout, check=_has_id,
        )  # fmt: skip


class ActionsResource:
    def __init__(self, transport: SyncTransport) -> None:
        self._t = transport

    def propose(
        self,
        proposal: ActionProposal,
        *,
        idempotency_key: str | None = None,
        request_timeout: float | None = None,
    ) -> ProposeActionResult:
        """Propose an action. Safe to repeat: one action per idempotency key."""
        key = _propose_key(idempotency_key)
        body = build_create_action_body(proposal, key)
        try:
            response = self._t.request(
                "POST", "/v1/actions", auth=True, body=body,
                timeout=request_timeout, check=_check_proposed,
            )  # fmt: skip
        except TerragentError as error:
            error.idempotency_key = key
            raise
        return _propose_result(response, key)

    def get(self, id: str, *, request_timeout: float | None = None) -> ActionDetail:
        return self._t.request(  # type: ignore[return-value]
            "GET", f"/v1/actions/{assert_id(id, 'id')}", auth=True,
            timeout=request_timeout, check=_is_action_like,
        )  # fmt: skip

    def list(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_timeout: float | None = None,
    ) -> Page:
        return self._t.request(  # type: ignore[return-value]
            "GET", "/v1/actions", auth=True,
            query=_list_query(agent_id, status, limit, cursor),
            timeout=request_timeout, check=_has_items,
        )  # fmt: skip

    def iterate(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_timeout: float | None = None,
    ) -> Iterator[Action]:
        """Yield every action, following `nextCursor` page by page."""
        seen: set[str] = set()
        while True:
            page = self.list(
                agent_id=agent_id, status=status, limit=limit, cursor=cursor,
                request_timeout=request_timeout,
            )  # fmt: skip
            yield from page["items"]
            next_cursor = page.get("nextCursor")
            if not isinstance(next_cursor, str) or next_cursor == "":
                return
            if next_cursor in seen:
                raise _same_cursor()
            seen.add(next_cursor)
            cursor = next_cursor

    def wait_for(
        self,
        id: str,
        *,
        until: str | Sequence[str] | Callable[[ActionDetail], bool] | None = None,
        timeout: float = DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> WaitForResult:
        """Poll `get` until a final status, until ``until`` matches, or ``timeout`` seconds.

        Returns a result to branch on; a timeout is a ``timed_out`` outcome, not an exception.
        """
        timeout_s, interval, matches = _wait_settings(id, until, timeout, poll_interval)
        deadline = time.monotonic() + timeout_s
        while True:
            action = self.get(id)
            stopped = _stopped(action, matches)
            if stopped is not None:
                return stopped
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return WaitForResult("timed_out", action)
            _t.sleep(min(interval, remaining))


class Terragent:
    """Synchronous client. Holds one API key; it can propose, never approve or sign."""

    VERSION: str = SDK_VERSION

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = _t.DEFAULT_BASE_URL,
        timeout: float = _t.DEFAULT_TIMEOUT,
        max_retries: int = _t.DEFAULT_MAX_RETRIES,
        http_client: httpx.Client | None = None,
    ) -> None:
        """
        :param api_key: Developer API key (``tg_test_...``). Sent only as a Bearer token to
            ``base_url``; never shown in errors, ``repr`` or logs.
        :param base_url: Defaults to https://terragent.tech. https only (http for localhost).
        :param timeout: Seconds per attempt, body included. Default 20.
        :param max_retries: Retries of a safe request (GET, propose). Default 2.
        :param http_client: Your own ``httpx.Client`` (proxies, tests).
        """
        core = _Core(api_key, base_url, timeout, max_retries)
        self._core = core
        self._transport = SyncTransport(core, http_client)
        self.agents = AgentsResource(self._transport)
        self.actions = ActionsResource(self._transport)

    @property
    def base_url(self) -> str:
        return self._core.base_url

    @property
    def api_key_prefix(self) -> str:
        return self._core.key_prefix

    def health(self, *, request_timeout: float | None = None) -> HealthResponse:
        return self._transport.request(  # type: ignore[return-value]
            "GET", "/v1/health", auth=False, timeout=request_timeout, check=_check_health
        )

    def meta(self, *, request_timeout: float | None = None) -> MetaResponse:
        """What this deployment supports: chains, assets, timeouts. Public; no key is sent."""
        return self._transport.request(  # type: ignore[return-value]
            "GET", "/v1/meta", auth=False, timeout=request_timeout, check=_check_meta
        )

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> Terragent:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return _redacted_repr("Terragent", self._core)

    __str__ = __repr__

    def to_dict(self) -> dict[str, Any]:
        return _info(self._core)


# ---------------------------------------------------------------------------
# Asynchronous client
# ---------------------------------------------------------------------------


class AsyncAgentsResource:
    def __init__(self, transport: AsyncTransport) -> None:
        self._t = transport

    async def register(
        self,
        *,
        name: str,
        wallet_id: str,
        description: str | None = None,
        request_timeout: float | None = None,
    ) -> Agent:
        return await self._t.request(  # type: ignore[return-value]
            "POST", "/v1/agents", auth=True, body=_register_body(name, wallet_id, description),
            timeout=request_timeout, check=_has_id,
        )  # fmt: skip

    async def list(self, *, request_timeout: float | None = None) -> ItemList:
        return await self._t.request(  # type: ignore[return-value]
            "GET", "/v1/agents", auth=True, timeout=request_timeout, check=_has_items
        )

    async def get(self, id: str, *, request_timeout: float | None = None) -> Agent:
        return await self._t.request(  # type: ignore[return-value]
            "GET", f"/v1/agents/{assert_id(id, 'id')}", auth=True,
            timeout=request_timeout, check=_has_id,
        )  # fmt: skip


class AsyncActionsResource:
    def __init__(self, transport: AsyncTransport) -> None:
        self._t = transport

    async def propose(
        self,
        proposal: ActionProposal,
        *,
        idempotency_key: str | None = None,
        request_timeout: float | None = None,
    ) -> ProposeActionResult:
        key = _propose_key(idempotency_key)
        body = build_create_action_body(proposal, key)
        try:
            response = await self._t.request(
                "POST", "/v1/actions", auth=True, body=body,
                timeout=request_timeout, check=_check_proposed,
            )  # fmt: skip
        except TerragentError as error:
            error.idempotency_key = key
            raise
        return _propose_result(response, key)

    async def get(self, id: str, *, request_timeout: float | None = None) -> ActionDetail:
        return await self._t.request(  # type: ignore[return-value]
            "GET", f"/v1/actions/{assert_id(id, 'id')}", auth=True,
            timeout=request_timeout, check=_is_action_like,
        )  # fmt: skip

    async def list(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_timeout: float | None = None,
    ) -> Page:
        return await self._t.request(  # type: ignore[return-value]
            "GET", "/v1/actions", auth=True,
            query=_list_query(agent_id, status, limit, cursor),
            timeout=request_timeout, check=_has_items,
        )  # fmt: skip

    async def iterate(
        self,
        *,
        agent_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_timeout: float | None = None,
    ) -> AsyncIterator[Action]:
        seen: set[str] = set()
        while True:
            page = await self.list(
                agent_id=agent_id, status=status, limit=limit, cursor=cursor,
                request_timeout=request_timeout,
            )  # fmt: skip
            for item in page["items"]:
                yield item
            next_cursor = page.get("nextCursor")
            if not isinstance(next_cursor, str) or next_cursor == "":
                return
            if next_cursor in seen:
                raise _same_cursor()
            seen.add(next_cursor)
            cursor = next_cursor

    async def wait_for(
        self,
        id: str,
        *,
        until: str | Sequence[str] | Callable[[ActionDetail], bool] | None = None,
        timeout: float = DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
    ) -> WaitForResult:
        timeout_s, interval, matches = _wait_settings(id, until, timeout, poll_interval)
        deadline = time.monotonic() + timeout_s
        while True:
            action = await self.get(id)
            stopped = _stopped(action, matches)
            if stopped is not None:
                return stopped
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return WaitForResult("timed_out", action)
            await _t.async_sleep(min(interval, remaining))


class AsyncTerragent:
    """Asynchronous client with the same surface as `Terragent`."""

    VERSION: str = SDK_VERSION

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = _t.DEFAULT_BASE_URL,
        timeout: float = _t.DEFAULT_TIMEOUT,
        max_retries: int = _t.DEFAULT_MAX_RETRIES,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        core = _Core(api_key, base_url, timeout, max_retries)
        self._core = core
        self._transport = AsyncTransport(core, http_client)
        self.agents = AsyncAgentsResource(self._transport)
        self.actions = AsyncActionsResource(self._transport)

    @property
    def base_url(self) -> str:
        return self._core.base_url

    @property
    def api_key_prefix(self) -> str:
        return self._core.key_prefix

    async def health(self, *, request_timeout: float | None = None) -> HealthResponse:
        return await self._transport.request(  # type: ignore[return-value]
            "GET", "/v1/health", auth=False, timeout=request_timeout, check=_check_health
        )

    async def meta(self, *, request_timeout: float | None = None) -> MetaResponse:
        return await self._transport.request(  # type: ignore[return-value]
            "GET", "/v1/meta", auth=False, timeout=request_timeout, check=_check_meta
        )

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def __aenter__(self) -> AsyncTerragent:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    def __repr__(self) -> str:
        return _redacted_repr("AsyncTerragent", self._core)

    __str__ = __repr__

    def to_dict(self) -> dict[str, Any]:
        return _info(self._core)
