"""Webhook signature verification.

Terragent signs each delivery with the header ``Terragent-Signature: t=<unix seconds>,v1=<hex>``.
``v1`` is HMAC-SHA256 over ``"<t>.<raw body>"`` keyed with the endpoint's secret string.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time

from .errors import TerragentInputError

_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")


def verify_webhook_signature(
    payload: str | bytes,
    header: str,
    secret: str,
    tolerance_seconds: int = 300,
    now: int | None = None,
) -> bool:
    """Return True only if ``header`` is a valid, fresh signature of the raw ``payload``.

    Pass the body exactly as received (before any JSON parsing). The comparison is constant
    time, several ``v1`` values are accepted (secret rotation), and unknown schemes are ignored.
    Any malformed or stale header returns False.
    """
    if not isinstance(secret, str) or secret == "":
        raise TerragentInputError("secret must be the endpoint's signing secret string.")
    if not isinstance(payload, (str, bytes)):
        raise TerragentInputError("payload must be the raw request body as str or bytes.")
    if not isinstance(header, str) or header == "":
        return False

    timestamp: str | None = None
    signatures: list[str] = []
    for part in header.split(","):
        name, sep, value = part.strip().partition("=")
        if not sep:
            continue
        if name == "t":
            if timestamp is not None:
                return False
            timestamp = value
        elif name == "v1":
            signatures.append(value)
    if timestamp is None or not (timestamp.isascii() and timestamp.isdigit()) or not signatures:
        return False

    current = int(time.time()) if now is None else now
    if abs(current - int(timestamp)) > tolerance_seconds:
        return False

    body = payload.encode("utf-8") if isinstance(payload, str) else payload
    expected = hmac.new(
        secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256
    ).hexdigest()
    ok = False
    for candidate in signatures:
        if _HEX_RE.fullmatch(candidate) and hmac.compare_digest(
            candidate.lower().encode("ascii"), expected.encode("ascii")
        ):
            ok = True
    return ok
