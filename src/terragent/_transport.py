"""HTTP transport: authentication, timeouts, retries, error mapping and redaction.

Everything the SDK sends goes through `SyncTransport.request` or `AsyncTransport.request`.
The two share `_Core` for everything that is not I/O.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from collections.abc import Callable, Mapping
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from ._version import SDK_VERSION
from .api_key import api_key_prefix, assert_api_key, create_redactor
from .errors import (
    TerragentApiError,
    TerragentConnectionError,
    TerragentInputError,
    TerragentTimeoutError,
    create_api_error,
)
from .types import ERROR_CODES, ErrorDetail

DEFAULT_BASE_URL = "https://terragent.tech"
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_RETRIES = 2

_BACKOFF_BASE = 0.5
_BACKOFF_MAX = 8.0
#: A longer Retry-After than this is returned to the caller instead of slept on.
_MAX_RETRY_AFTER = 60.0
_MAX_RETRIES_LIMIT = 10
_RAW_BODY_PREVIEW = 300
_LOCAL_HOSTNAMES = ("localhost", "127.0.0.1", "::1")

Check = Callable[[dict[str, Any]], bool]


def sleep(seconds: float) -> None:
    time.sleep(seconds)


async def async_sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def is_retryable_request(method: str, path: str) -> bool:
    """Only every GET and `POST /v1/actions` (de-duplicated by idempotency key) is repeated."""
    return method == "GET" or (method == "POST" and path == "/v1/actions")


def _is_transient(status: int) -> bool:
    return status == 429 or status >= 500


def backoff_delay(retries_so_far: int) -> float:
    """Exponential backoff with jitter: 50% to 100% of 0.5s, 1s, 2s, 4s, 8s."""
    ceiling = min(_BACKOFF_MAX, _BACKOFF_BASE * 2**retries_so_far)
    return ceiling / 2 + random.random() * (ceiling / 2)


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    text = value.strip()
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", text):
        return float(text)
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return max(0.0, float(int(when.timestamp() - time.time()) + 1))


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return None


def normalize_base_url(value: object) -> str:
    if not isinstance(value, str) or value == "":
        raise TerragentInputError(f"base_url must be a URL such as {DEFAULT_BASE_URL}.")
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        parts.port  # noqa: B018 - validates the port
    except ValueError:
        raise TerragentInputError(
            f"base_url must be an absolute URL such as {DEFAULT_BASE_URL}."
        ) from None
    if parts.scheme not in ("http", "https") or not hostname:
        raise TerragentInputError(f"base_url must be an absolute URL such as {DEFAULT_BASE_URL}.")
    if parts.username is not None or parts.password is not None:
        raise TerragentInputError("base_url must not contain a user name or password.")
    if parts.query or parts.fragment or "?" in value or "#" in value:
        raise TerragentInputError("base_url must not contain a query string or fragment.")
    if parts.scheme != "https" and hostname not in _LOCAL_HOSTNAMES:
        raise TerragentInputError(
            "base_url must use https, so the API key is never sent in clear text. "
            "Plain http is accepted for localhost only."
        )
    path = re.sub(r"/v1$", "", parts.path.rstrip("/"))
    return f"{parts.scheme}://{parts.netloc.lower()}{path}"


def _assert_timeout(value: object, field: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not value > 0
        or value == float("inf")
    ):
        raise TerragentInputError(f"{field} must be a positive number of seconds.")
    return float(value)


class _Core:
    """Validated configuration plus every non-I/O step of a request."""

    def __init__(
        self, api_key: object, base_url: object, timeout: object, max_retries: object
    ) -> None:
        key = assert_api_key(api_key)
        self.key_prefix = api_key_prefix(key)
        # The key is held only inside these closures, never as an attribute.
        self._authorization: Callable[[], str] = lambda: f"Bearer {key}"
        self._redact = create_redactor(key)
        self.base_url = normalize_base_url(base_url)
        self.timeout = _assert_timeout(timeout, "timeout")
        if (
            not isinstance(max_retries, int)
            or isinstance(max_retries, bool)
            or not 0 <= max_retries <= _MAX_RETRIES_LIMIT
        ):
            raise TerragentInputError(
                f"max_retries must be an integer from 0 to {_MAX_RETRIES_LIMIT}."
            )
        self.max_retries = max_retries

    def prepare(
        self,
        method: str,
        path: str,
        query: Mapping[str, str | None] | None,
        body: object | None,
        auth: bool,
        timeout: object | None,
    ) -> tuple[str, dict[str, str], bytes | None, float, int]:
        per_attempt = self.timeout if timeout is None else _assert_timeout(timeout, "timeout")
        retries = self.max_retries if is_retryable_request(method, path) else 0
        params = {k: v for k, v in (query or {}).items() if v is not None}
        url = f"{self.base_url}{path}"
        if params:
            url += "?" + str(httpx.QueryParams(params))
        headers = {"Accept": "application/json", "User-Agent": f"terragent-python/{SDK_VERSION}"}
        if auth:
            headers["Authorization"] = self._authorization()
        content: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            content = json.dumps(body, separators=(",", ":")).encode("utf-8")
        return url, headers, content, per_attempt, retries

    def sanitize(self, error: BaseException) -> str:
        text = f"{type(error).__name__}: {error}" if str(error) else type(error).__name__
        return self._redact(text)

    def not_retried_note(self, method: str, path: str) -> str:
        if is_retryable_request(method, path):
            return ""
        return (
            " This request is not idempotent, so it was not retried; "
            "it may or may not have been processed."
        )

    def timeout_error(self, method: str, path: str, timeout: float) -> TerragentTimeoutError:
        return TerragentTimeoutError(
            f"No response from the Terragent API within {timeout:g} s ({method} {path})."
            + self.not_retried_note(method, path),
            method=method,
            path=path,
            timeout=timeout,
        )

    def connection_error(
        self, method: str, path: str, error: BaseException
    ) -> TerragentConnectionError:
        return TerragentConnectionError(
            f"Could not reach the Terragent API ({method} {path}): {self.sanitize(error)}."
            + self.not_retried_note(method, path),
            method=method,
            path=path,
        )

    def _request_id(self, headers: Mapping[str, str], from_body: object) -> str | None:
        if isinstance(from_body, str) and from_body != "":
            candidate: str | None = from_body
        else:
            candidate = headers.get("x-request-id") or headers.get("cf-ray")
        return self._redact(candidate) if candidate else None

    def success(
        self,
        method: str,
        path: str,
        status: int,
        headers: Mapping[str, str],
        text: str,
        check: Check | None,
    ) -> dict[str, Any]:
        parsed = _parse_json(text)
        if not isinstance(parsed, dict) or (check is not None and not check(parsed)):
            raise create_api_error(
                f"The Terragent API answered {method} {path} with HTTP {status}, but the body was "
                + (
                    "not valid JSON."
                    if parsed is None
                    else "not the JSON object this SDK version expects."
                ),
                status=status,
                code="UNKNOWN_ERROR",
                server_code=None,
                request_id=self._request_id(headers, None),
                details=[],
                retryable=False,
                retry_after_seconds=None,
                method=method,
                path=path,
                raw_body=self._redact(text[:_RAW_BODY_PREVIEW]) if text else None,
            )
        return parsed

    def api_error(
        self, method: str, path: str, status: int, headers: Mapping[str, str], text: str
    ) -> TerragentApiError:
        redact = self._redact
        parsed = _parse_json(text)
        envelope = parsed.get("error") if isinstance(parsed, dict) else None
        if not isinstance(envelope, dict):
            envelope = None
        raw_code = envelope.get("code") if envelope else None
        server_code = redact(raw_code) if isinstance(raw_code, str) else None
        code = "UNKNOWN_ERROR"
        if server_code is not None:
            if server_code in ERROR_CODES:
                code = server_code
        elif status == 401:
            code = "UNAUTHENTICATED"
        elif status == 404:
            code = "NOT_FOUND"
        elif status == 429:
            code = "RATE_LIMITED"

        details: list[ErrorDetail] = []
        raw_details = envelope.get("details") if envelope else None
        if isinstance(raw_details, list):
            for entry in raw_details:
                if (
                    isinstance(entry, dict)
                    and isinstance(entry.get("path"), str)
                    and isinstance(entry.get("message"), str)
                ):
                    details.append(
                        {"path": redact(entry["path"]), "message": redact(entry["message"])}
                    )

        is_envelope = envelope is not None and server_code is not None
        redirected = 300 <= status < 400
        message_raw = envelope.get("message") if envelope else None
        if isinstance(message_raw, str) and message_raw != "":
            message = redact(message_raw)
        elif redirected:
            location = headers.get("location")
            message = (
                f"The Terragent API answered {method} {path} with a redirect (HTTP {status})"
                + (f" to {redact(location)}" if location else "")
                + ". The SDK never follows redirects, so the API key is not sent to another "
                "address. Set base_url to the final address."
            )
        else:
            content_type = headers.get("content-type")
            message = f"The Terragent API answered {method} {path} with HTTP {status}" + (
                " and no error message."
                if is_envelope
                else " and a body that is not a Terragent error"
                + (f" ({redact(content_type)})" if content_type else "")
                + "."
            )

        retryable = envelope.get("retryable") if envelope else None
        return create_api_error(
            message,
            status=status,
            code=code,
            server_code=server_code,
            request_id=self._request_id(headers, envelope.get("requestId") if envelope else None),
            details=details,
            retryable=retryable if isinstance(retryable, bool) else _is_transient(status),
            retry_after_seconds=_parse_retry_after(headers.get("retry-after")),
            method=method,
            path=path,
            raw_body=None if is_envelope or not text else redact(text[:_RAW_BODY_PREVIEW]),
        )

    def retry_delay(self, error: TerragentApiError, retries: int, max_retries: int) -> float | None:
        """Seconds to wait before repeating, or None when the error must be raised."""
        if not _is_transient(error.status) or retries >= max_retries:
            return None
        retry_after = error.retry_after_seconds
        # Do not hold the caller for more than a minute: hand the error back with
        # retry_after_seconds so the caller can schedule the retry itself.
        if retry_after is not None and retry_after > _MAX_RETRY_AFTER:
            return None
        return max(retry_after or 0.0, backoff_delay(retries))


class SyncTransport:
    def __init__(self, core: _Core, http_client: httpx.Client | None) -> None:
        self.core = core
        self._http = http_client or httpx.Client()

    def close(self) -> None:
        self._http.close()

    def _exchange(
        self, method: str, path: str, url: str, headers: dict[str, str],
        content: bytes | None, timeout: float,
    ) -> tuple[int, httpx.Headers, str]:  # fmt: skip
        deadline = time.monotonic() + timeout
        try:
            request = self._http.build_request(
                method, url, headers=headers, content=content, timeout=timeout
            )
            response = self._http.send(
                request,
                stream=True,
                follow_redirects=False,  # the API key must never travel to another address
            )
            try:
                chunks: list[bytes] = []
                if not 300 <= response.status_code < 400:
                    for chunk in response.iter_bytes():
                        chunks.append(chunk)
                        if time.monotonic() > deadline:
                            raise httpx.ReadTimeout("deadline")
            finally:
                response.close()
        except httpx.TimeoutException:
            raise self.core.timeout_error(method, path, timeout) from None
        except (httpx.HTTPError, OSError) as error:
            raise self.core.connection_error(method, path, error) from None
        text = b"".join(chunks).decode("utf-8", errors="replace")
        return response.status_code, response.headers, text

    def request(
        self, method: str, path: str, *, auth: bool, query: Mapping[str, str | None] | None = None,
        body: object | None = None, timeout: float | None = None, check: Check | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        url, headers, content, per_attempt, max_retries = self.core.prepare(
            method, path, query, body, auth, timeout
        )
        retries = 0
        while True:
            try:
                status, resp_headers, text = self._exchange(
                    method, path, url, headers, content, per_attempt
                )
            except TerragentConnectionError:
                if retries < max_retries:
                    sleep(backoff_delay(retries))
                    retries += 1
                    continue
                raise
            if 200 <= status < 300:
                return self.core.success(method, path, status, resp_headers, text, check)
            error = self.core.api_error(method, path, status, resp_headers, text)
            delay = self.core.retry_delay(error, retries, max_retries)
            if delay is None:
                raise error
            sleep(delay)
            retries += 1


class AsyncTransport:
    def __init__(self, core: _Core, http_client: httpx.AsyncClient | None) -> None:
        self.core = core
        self._http = http_client or httpx.AsyncClient()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _exchange(
        self, method: str, path: str, url: str, headers: dict[str, str],
        content: bytes | None, timeout: float,
    ) -> tuple[int, httpx.Headers, str]:  # fmt: skip
        async def attempt() -> tuple[int, httpx.Headers, str]:
            request = self._http.build_request(
                method, url, headers=headers, content=content, timeout=timeout
            )
            response = await self._http.send(request, stream=True, follow_redirects=False)
            try:
                chunks: list[bytes] = []
                if not 300 <= response.status_code < 400:
                    async for chunk in response.aiter_bytes():
                        chunks.append(chunk)
            finally:
                await response.aclose()
            return (
                response.status_code,
                response.headers,
                b"".join(chunks).decode("utf-8", errors="replace"),
            )

        try:
            # One deadline covers the whole attempt, body included.
            return await asyncio.wait_for(attempt(), timeout)
        except (asyncio.TimeoutError, httpx.TimeoutException):
            raise self.core.timeout_error(method, path, timeout) from None
        except (httpx.HTTPError, OSError) as error:
            raise self.core.connection_error(method, path, error) from None

    async def request(
        self, method: str, path: str, *, auth: bool, query: Mapping[str, str | None] | None = None,
        body: object | None = None, timeout: float | None = None, check: Check | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        url, headers, content, per_attempt, max_retries = self.core.prepare(
            method, path, query, body, auth, timeout
        )
        retries = 0
        while True:
            try:
                status, resp_headers, text = await self._exchange(
                    method, path, url, headers, content, per_attempt
                )
            except TerragentConnectionError:
                if retries < max_retries:
                    await async_sleep(backoff_delay(retries))
                    retries += 1
                    continue
                raise
            if 200 <= status < 300:
                return self.core.success(method, path, status, resp_headers, text, check)
            error = self.core.api_error(method, path, status, resp_headers, text)
            delay = self.core.retry_delay(error, retries, max_retries)
            if delay is None:
                raise error
            await async_sleep(delay)
            retries += 1
