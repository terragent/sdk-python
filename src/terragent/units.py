"""Exact base-unit arithmetic. Integers only: nothing here uses floats or rounds."""

from __future__ import annotations

import re

from .errors import TerragentInputError

#: Largest amount an EVM token can represent.
MAX_UINT256 = (1 << 256) - 1

_MAX_DECIMALS = 36
_BASE_UNIT_RE = re.compile(r"(0|[1-9][0-9]*)")
_DECIMAL_RE = re.compile(r"(0|[1-9][0-9]*)(\.[0-9]+)?")


def _describe(value: object) -> str:
    if isinstance(value, str):
        return repr(value if len(value) <= 40 else value[:40] + "...")
    if isinstance(value, (int, float, bool)):
        return repr(value)
    return type(value).__name__


def _assert_decimals(decimals: object) -> int:
    if (
        not isinstance(decimals, int)
        or isinstance(decimals, bool)
        or not 0 <= decimals <= _MAX_DECIMALS
    ):
        raise TerragentInputError(
            f"decimals must be an integer from 0 to {_MAX_DECIMALS}, received {_describe(decimals)}."
        )
    return decimals


def parse_units(value: str, decimals: int) -> int:
    """Convert a decimal string such as ``"1.5"`` to base units, exactly.

    The value must be a string: a ``float`` is refused because floating point cannot represent
    decimal amounts exactly. No sign, exponent or separators, no more fractional digits than
    the asset has, and never any rounding.

    >>> parse_units("1.5", 6)
    1500000
    """
    _assert_decimals(decimals)
    if not isinstance(value, str):
        hint = (
            ". A float cannot represent token amounts exactly; pass the amount as a string."
            if isinstance(value, float)
            else "."
        )
        raise TerragentInputError(
            f'parse_units needs the amount as a decimal string such as "1.5", received '
            f"{_describe(value)}{hint}"
        )
    text = value.strip()
    if not _DECIMAL_RE.fullmatch(text) or not text.isascii():
        raise TerragentInputError(
            f"Not a plain decimal number: {_describe(value)}. Use digits with an optional "
            'fraction, for example "1.5": no sign, exponent or separators.'
        )
    whole, _, fraction = text.partition(".")
    if len(fraction) > decimals:
        raise TerragentInputError(
            f"Too many decimal places: {len(fraction)} given, the asset supports {decimals}. "
            "Amounts are never rounded."
        )
    result = int(whole) * 10**decimals + int(fraction.ljust(decimals, "0") or "0")
    if result > MAX_UINT256:
        raise TerragentInputError("Amount exceeds the largest token amount (uint256).")
    return result


def format_units(value: int, decimals: int) -> str:
    """Convert base units to an exact decimal string without trailing zeros.

    >>> format_units(1500000, 6)
    '1.5'
    """
    _assert_decimals(decimals)
    if not isinstance(value, int) or isinstance(value, bool):
        raise TerragentInputError(
            f"format_units needs the amount as an int in base units, received {_describe(value)}."
        )
    if value < 0:
        raise TerragentInputError("Negative amounts are not supported.")
    if decimals == 0:
        return str(value)
    whole, rest = divmod(value, 10**decimals)
    fraction = str(rest).rjust(decimals, "0").rstrip("0")
    return f"{whole}.{fraction}" if fraction else str(whole)


def to_base_unit_string(value: object, field: str) -> str:
    """Validate an amount in base units and return its canonical wire form (a digit string)."""
    if isinstance(value, float):
        raise TerragentInputError(
            f"{field} must be an int or a base-unit integer string, not a float (received "
            f'{_describe(value)}). Floating point cannot represent token amounts exactly. Use '
            'parse_units("1.5", decimals) to get base units.'
        )
    if isinstance(value, bool):
        raise TerragentInputError(f"{field} must be an int or a base-unit integer string.")
    if isinstance(value, int):
        if value < 0:
            raise TerragentInputError(f"{field} must not be negative.")
        text = str(value)
    elif isinstance(value, str):
        if len(value) > 78 or not value.isascii() or not _BASE_UNIT_RE.fullmatch(value):
            raise TerragentInputError(
                f"{field} must be an integer in base units with no decimal point, sign or "
                f"leading zeros, received {_describe(value)}. "
                'Use parse_units("1.5", decimals) to convert a human amount.'
            )
        text = value
    else:
        raise TerragentInputError(
            f"{field} must be an int or a base-unit integer string, received {_describe(value)}."
        )
    if int(text) > MAX_UINT256:
        raise TerragentInputError(f"{field} exceeds the largest token amount (uint256).")
    return text
