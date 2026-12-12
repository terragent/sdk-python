from __future__ import annotations

from decimal import Decimal

import pytest

from terragent import (
    MAX_UINT256,
    TerragentInputError,
    format_units,
    parse_units,
    verify_webhook_signature,
)

SECRET = "whsec_test_4f1c2d3e5a6b7c8d9e0f1a2b3c4d5e6f"
T = 1765531200
BODY = (
    '{"id":"00000000-0000-4000-8000-0000000000f1","type":"action.status_changed","apiVersion":"v1",'
    '"createdAt":"2026-12-12T09:20:00.000Z","projectId":"00000000-0000-4000-8000-0000000000a9",'
    '"data":{"actionId":"00000000-0000-4000-8000-0000000000d1","agentId":"00000000-0000-4000-8000-0000000000a1",'
    '"status":"AWAITING_APPROVAL","previousStatus":null,"statusReason":null}}'
)
SIG = "29379a56562b0c4acf6b11d08db095f42c226eead395c66781b8d3a1c7e41c23"
HEADER = f"t={T},v1={SIG}"


@pytest.mark.parametrize(
    ("value", "dec", "expected"),
    [("1.5", 6, 1_500_000), ("0", 6, 0), ("1", 0, 1), ("0.000001", 6, 1), ("12345678901234567890.123456789012345678", 18, 12345678901234567890123456789012345678)],
)
def test_parse_units_exact(value, dec, expected):
    assert parse_units(value, dec) == expected


@pytest.mark.parametrize(
    "bad", ["0.0000001", "1e6", "-1", "+1", "1,000", "", ".5", "1.", "01", "1 000", "１"]
)
def test_parse_units_refuses(bad):
    with pytest.raises(TerragentInputError):
        parse_units(bad, 6)


@pytest.mark.parametrize("bad", [1.5, 1, Decimal("1.5"), None, True])
def test_parse_units_refuses_non_strings(bad):
    with pytest.raises(TerragentInputError):
        parse_units(bad, 6)  # type: ignore[arg-type]


def test_parse_units_limits():
    with pytest.raises(TerragentInputError):
        parse_units("1", 37)
    with pytest.raises(TerragentInputError):
        parse_units(str(MAX_UINT256 + 1), 0)
    assert parse_units(str(MAX_UINT256), 0) == MAX_UINT256


def test_format_units_roundtrip():
    assert format_units(1_500_000, 6) == "1.5"
    assert format_units(1, 6) == "0.000001"
    assert format_units(2_000_000, 6) == "2"
    assert format_units(7, 0) == "7"
    for v in (0, 1, 999_999, 10**30 + 1):
        assert parse_units(format_units(v, 18), 18) == v
    for bad in (1.5, "1", -1, True):
        with pytest.raises(TerragentInputError):
            format_units(bad, 6)  # type: ignore[arg-type]


def test_webhook_vector():
    assert verify_webhook_signature(BODY, HEADER, SECRET, now=T)
    assert verify_webhook_signature(BODY.encode(), HEADER, SECRET, now=T + 299)


def test_webhook_rejections():
    assert not verify_webhook_signature(BODY, HEADER, SECRET, now=T + 301)  # stale
    assert not verify_webhook_signature(BODY, HEADER, SECRET, now=T - 301)  # future
    assert not verify_webhook_signature(BODY + " ", HEADER, SECRET, now=T)  # tampered body
    assert not verify_webhook_signature(BODY, HEADER, SECRET + "x", now=T)  # wrong secret
    assert not verify_webhook_signature(BODY, f"t={T + 1},v1={SIG}", SECRET, now=T)  # t is signed
    for bad in ("", "garbage", f"t={T}", f"v1={SIG}", f"t=abc,v1={SIG}", f"t={T},v1=zz", f"t={T},v1={SIG[:-1]}"):
        assert not verify_webhook_signature(BODY, bad, SECRET, now=T)


def test_webhook_multiple_v1_and_unknown_schemes():
    other = "0" * 64
    assert verify_webhook_signature(BODY, f"t={T},v1={other},v1={SIG}", SECRET, now=T)
    assert verify_webhook_signature(BODY, f"v0=abc,t={T},v2=xyz,v1={SIG}", SECRET, now=T)
    assert verify_webhook_signature(BODY, f"t={T}, v1={SIG.upper()}", SECRET, now=T)
    assert not verify_webhook_signature(BODY, f"t={T},v2={SIG}", SECRET, now=T)
    assert verify_webhook_signature(BODY, HEADER, SECRET, tolerance_seconds=10, now=T + 10)
    assert not verify_webhook_signature(BODY, HEADER, SECRET, tolerance_seconds=10, now=T + 11)


def test_webhook_default_now_uses_clock():
    assert not verify_webhook_signature(BODY, HEADER, SECRET)  # 2026 vector, real clock differs
