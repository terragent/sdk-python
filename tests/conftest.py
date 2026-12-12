from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

import terragent._transport as transport
import terragent.client as client_module

SECRET = "S" * 43
API_KEY = f"tg_test_AbCdEfGhIj_{SECRET}"
AGENT_ID = "00000000-0000-4000-8000-0000000000a1"
WALLET_ID = "00000000-0000-4000-8000-0000000000b1"
MANDATE_ID = "00000000-0000-4000-8000-0000000000c1"
ACTION_ID = "00000000-0000-4000-8000-0000000000d1"
DEST = "0x" + "ab" * 20


def action(status: str = "AWAITING_APPROVAL", **extra: object) -> dict:
    return {
        "id": ACTION_ID, "agentId": AGENT_ID, "status": status, "actionType": "TRANSFER",
        "chainId": 84532, **extra,
    }  # fmt: skip


def error_body(code: str, message: str = "nope", **extra: object) -> dict:
    return {"error": {"code": code, "message": message, "requestId": "req_1", **extra}}


def proposal() -> dict:
    from terragent import transfer_proposal

    return dict(
        transfer_proposal(
            agent_id=AGENT_ID, wallet_id=WALLET_ID, mandate_id=MANDATE_ID, chain_id=84532,
            asset_id="asset-usdc", amount_base_units=1_500_000, destination=DEST,
            description="Invoice 42",
        )  # fmt: skip
    )


class Recorder:
    """Records requests and answers from a queue of responses (or exceptions)."""

    def __init__(self, *responses: httpx.Response | Exception | Callable[[httpx.Request], httpx.Response]):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(request)
        return item

    def body(self, index: int = 0) -> dict:
        return json.loads(self.requests[index].content)


def jr(status: int, body: object, **headers: str) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []

    async def async_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(transport, "sleep", slept.append)
    monkeypatch.setattr(transport, "async_sleep", async_sleep)
    return slept
