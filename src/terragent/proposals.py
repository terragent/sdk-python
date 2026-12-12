"""Proposal building and validation."""

from __future__ import annotations

import re
import uuid
from typing import Any

from .errors import TerragentInputError
from .types import ACTION_TYPES, ActionProposal
from .units import to_base_unit_string

_IDEMPOTENCY_KEY_RE = re.compile(r"[A-Za-z0-9._:-]{8,128}")
_EVM_ADDRESS_RE = re.compile(r"0x[0-9a-fA-F]{40}")
_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

_PROPOSAL_KEYS = ("agentId", "walletId", "mandateId", "actionType", "chainId", "intent")
_INTENT_KEYS = ("description", "assetId", "amountBaseUnits", "destination")
_TRANSFER_KEYS = (
    "agent_id", "wallet_id", "mandate_id", "chain_id", "asset_id",
    "amount_base_units", "destination", "description",
)  # fmt: skip


def _assert_known_keys(value: dict[str, Any], allowed: tuple[str, ...], what: str) -> None:
    unknown = [k for k in value if k not in allowed]
    if not unknown:
        return
    hint = (
        " Pass the idempotency key as an argument: propose(proposal, idempotency_key=...)."
        if "idempotencyKey" in unknown or "idempotency_key" in unknown
        else ""
    )
    names = ", ".join(repr(str(k)[:40]) for k in unknown)
    raise TerragentInputError(
        f"Unknown {what} field{'s' if len(unknown) > 1 else ''}: {names}. "
        f"Allowed fields: {', '.join(allowed)}.{hint}"
    )


def _require_string(value: object, field: str) -> str:
    if not isinstance(value, str) or value == "":
        raise TerragentInputError(f"{field} must be a non-empty string.")
    return value


def assert_id(value: object, field: str) -> str:
    """Check that a value is shaped like a UUID before it is placed in a URL path."""
    if not isinstance(value, str) or not _UUID_RE.fullmatch(value):
        raise TerragentInputError(
            f'{field} must be a UUID such as "123e4567-e89b-42d3-a456-426614174000".'
        )
    return value


def assert_idempotency_key(value: object) -> str:
    if not isinstance(value, str) or not _IDEMPOTENCY_KEY_RE.fullmatch(value):
        raise TerragentInputError(
            "idempotency_key must be 8 to 128 characters using only letters, digits, dot, "
            "underscore, colon or hyphen."
        )
    return value


def generate_idempotency_key() -> str:
    """A fresh random idempotency key (a version 4 UUID).

    Generate it once per intended action and store it before you propose, so a crash or a lost
    response can be retried with the same key and the action is still created only once.
    """
    return str(uuid.uuid4())


def normalize_proposal(proposal: object) -> ActionProposal:
    if not isinstance(proposal, dict):
        raise TerragentInputError(
            "The proposal must be a dict. Build one with transfer_proposal()."
        )
    _assert_known_keys(proposal, _PROPOSAL_KEYS, "proposal")
    action_type = proposal.get("actionType")
    if not isinstance(action_type, str) or action_type not in ACTION_TYPES:
        raise TerragentInputError(f"actionType must be one of: {', '.join(ACTION_TYPES)}.")
    chain_id = proposal.get("chainId")
    if not isinstance(chain_id, int) or isinstance(chain_id, bool) or chain_id <= 0:
        raise TerragentInputError(
            "chainId must be a positive integer, for example 84532 for Base Sepolia."
        )
    intent = proposal.get("intent")
    if not isinstance(intent, dict):
        raise TerragentInputError("intent must be a dict.")
    _assert_known_keys(intent, _INTENT_KEYS, "intent")

    amount = to_base_unit_string(intent.get("amountBaseUnits"), "amountBaseUnits")
    if int(amount) == 0:
        raise TerragentInputError("amountBaseUnits must be greater than zero.")
    destination = _require_string(intent.get("destination"), "destination")
    if not _EVM_ADDRESS_RE.fullmatch(destination):
        raise TerragentInputError(
            "destination must be an EVM address: 0x followed by 40 hexadecimal characters."
        )
    description = intent.get("description")
    if description is not None and not isinstance(description, str):
        raise TerragentInputError("description must be a string when it is given.")

    wire_intent: dict[str, Any] = {}
    if description is not None:
        wire_intent["description"] = description
    wire_intent["assetId"] = _require_string(intent.get("assetId"), "assetId")
    wire_intent["amountBaseUnits"] = amount
    wire_intent["destination"] = destination
    return {  # type: ignore[return-value]
        "agentId": _require_string(proposal.get("agentId"), "agentId"),
        "walletId": _require_string(proposal.get("walletId"), "walletId"),
        "mandateId": _require_string(proposal.get("mandateId"), "mandateId"),
        "actionType": action_type,
        "chainId": chain_id,
        "intent": wire_intent,
    }


def build_create_action_body(proposal: object, idempotency_key: str) -> dict[str, Any]:
    """Validate a proposal and build the exact JSON body of `POST /v1/actions`."""
    return {**normalize_proposal(proposal), "idempotencyKey": idempotency_key}


def transfer_proposal(
    *,
    agent_id: str,
    wallet_id: str,
    mandate_id: str,
    chain_id: int,
    asset_id: str,
    amount_base_units: int | str,
    destination: str,
    description: str | None = None,
) -> ActionProposal:
    """Build a transfer proposal for ``client.actions.propose``.

    This only builds and checks a plain dict. It sends nothing, moves nothing and signs
    nothing: a proposal is a request that Terragent evaluates against the owner's mandate, and
    that the owner approves and signs in their own wallet.

    ``amount_base_units`` is a strictly positive int or base-unit integer string. A float is
    refused. Use ``parse_units("1.5", asset["decimals"])``.
    """
    intent: dict[str, Any] = {
        "assetId": asset_id,
        "amountBaseUnits": amount_base_units,
        "destination": destination,
    }
    if description is not None:
        intent["description"] = description
    return normalize_proposal(
        {
            "agentId": agent_id,
            "walletId": wallet_id,
            "mandateId": mandate_id,
            "actionType": "TRANSFER",
            "chainId": chain_id,
            "intent": intent,
        }
    )
