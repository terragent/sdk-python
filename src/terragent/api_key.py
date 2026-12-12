"""Developer API key handling: `tg_test_<10 characters>_<43 characters>`."""

from __future__ import annotations

import re
from collections.abc import Callable

from .errors import TerragentInputError

_API_KEY_RE = re.compile(r"tg_test_[A-Za-z0-9]{10}_[A-Za-z0-9_-]{43}")
_HEX_PRIVATE_KEY_RE = re.compile(r"(0x)?[0-9a-fA-F]{64}")
_SEED_WORD_COUNTS = (12, 15, 18, 21, 24)
_PREFIX_LENGTH = len("tg_test_") + 10

_NEVER_KEYS = (
    "Terragent never asks for, accepts or handles private keys or seed phrases. Nothing was sent. "
    "If that secret has been pasted, logged or stored anywhere it should not be, treat the wallet "
    "as exposed. Pass a Terragent developer API key (tg_test_...) instead."
)


def _looks_like_seed_phrase(value: str) -> bool:
    words = value.split()
    return len(words) in _SEED_WORD_COUNTS and all(re.fullmatch(r"[a-z]+", w) for w in words)


def assert_api_key(value: object) -> str:
    """Check that a value is a Terragent API key. The error never repeats the value."""
    if value is None or value == "":
        raise TerragentInputError(
            "api_key is required. Create a key in the Terragent developer dashboard and pass it "
            "explicitly, for example Terragent(api_key=os.environ['TERRAGENT_API_KEY'])."
        )
    if not isinstance(value, str):
        raise TerragentInputError("api_key must be a string.")
    if _API_KEY_RE.fullmatch(value):
        return value
    if _HEX_PRIVATE_KEY_RE.fullmatch(value.strip()):
        raise TerragentInputError(f"The value passed as api_key looks like a private key. {_NEVER_KEYS}")
    if _looks_like_seed_phrase(value):
        raise TerragentInputError(f"The value passed as api_key looks like a seed phrase. {_NEVER_KEYS}")
    if _API_KEY_RE.fullmatch(value.strip()):
        raise TerragentInputError(
            "api_key has leading or trailing whitespace (often a newline from an environment "
            "file). Remove it."
        )
    if re.match(r"bearer\s", value, re.IGNORECASE):
        raise TerragentInputError('Pass the API key itself, without the "Bearer " prefix.')
    if value.startswith("tg_live_"):
        raise TerragentInputError(
            "Terragent API keys begin with tg_test_ (a prefix kept from the preview), and they "
            "work on every enabled network, main networks included. A tg_live_ key is not a "
            "Terragent key. Nothing was sent."
        )
    raise TerragentInputError(
        "api_key is not a Terragent API key. Expected the full key that was shown once when it "
        "was created: tg_test_, a 10-character id, an underscore and a 43-character secret. "
        "Nothing was sent."
    )


def api_key_prefix(api_key: str) -> str:
    """The non-secret identifier of a key, for example `tg_test_AbCdEfGhIj`."""
    return api_key[:_PREFIX_LENGTH]


def create_redactor(api_key: str) -> Callable[[str], str]:
    """Build a function that removes the key from any text."""
    prefix = api_key_prefix(api_key)
    secret = api_key[_PREFIX_LENGTH + 1 :]

    def redact(text: str) -> str:
        if secret not in text:
            return text
        return text.replace(api_key, f"{prefix}_[redacted]").replace(secret, "[redacted]")

    return redact
