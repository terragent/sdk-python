from __future__ import annotations

import httpx
import pytest

from terragent import (
    AsyncTerragent,
    Terragent,
    TerragentApiError,
    TerragentAuthenticationError,
    TerragentConnectionError,
    TerragentIdempotencyKeyReusedError,
    TerragentInputError,
    TerragentNotFoundError,
    TerragentPlanLimitError,
    TerragentRateLimitError,
    TerragentTimeoutError,
    TerragentValidationError,
)

from .conftest import (
    ACTION_ID, AGENT_ID, API_KEY, SECRET, WALLET_ID, Recorder, action, error_body, jr, proposal,
)  # fmt: skip

META = {"chains": [{"name": "Base Sepolia", "executable": True}], "assets": []}


def make(rec: Recorder, **kw) -> Terragent:
    return Terragent(API_KEY, http_client=httpx.Client(transport=httpx.MockTransport(rec)), **kw)


def amake(rec: Recorder, **kw) -> AsyncTerragent:
    return AsyncTerragent(
        API_KEY, http_client=httpx.AsyncClient(transport=httpx.MockTransport(rec)), **kw
    )


# --- construction and refusals -------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    ["0x" + "ab" * 32, "ab" * 32, " ".join(["abandon"] * 11 + ["about"]), "tg_live_x", "nope", ""],
)
def test_bad_keys_refused_without_echo(bad):
    with pytest.raises(TerragentInputError) as exc:
        Terragent(bad)
    assert bad == "" or bad not in str(exc.value)
    if bad.startswith("0x") or bad == "ab" * 32:
        assert "private key" in str(exc.value)
    if "abandon" in bad:
        assert "seed phrase" in str(exc.value)


def test_key_whitespace_and_bearer_refused():
    with pytest.raises(TerragentInputError, match="whitespace"):
        Terragent(API_KEY + "\n")
    with pytest.raises(TerragentInputError, match="Bearer"):
        Terragent("Bearer " + API_KEY)


@pytest.mark.parametrize(
    "url", ["http://terragent.tech", "ftp://x", "https://u:p@terragent.tech", "https://a.b?x=1", "nope"]
)
def test_bad_base_url(url):
    with pytest.raises(TerragentInputError):
        Terragent(API_KEY, base_url=url)


def test_base_url_normalised_and_localhost_http_ok():
    assert Terragent(API_KEY, base_url="https://terragent.tech/v1/").base_url == "https://terragent.tech"
    assert Terragent(API_KEY, base_url="http://localhost:8787").base_url == "http://localhost:8787"
    assert Terragent(API_KEY, base_url="http://[::1]:8787").base_url == "http://[::1]:8787"


def test_key_never_in_repr_or_dict():
    c = Terragent(API_KEY)
    for text in (repr(c), str(c), str(c.to_dict()), f"{c!r}"):
        assert SECRET not in text
    assert c.api_key_prefix == "tg_test_AbCdEfGhIj"
    assert not any(SECRET in str(v) for v in vars(c._core).values())


# --- public endpoints, headers -------------------------------------------------------------


def test_meta_is_public_no_key_sent():
    rec = Recorder(jr(200, META))
    assert make(rec).meta()["chains"][0]["name"] == "Base Sepolia"
    req = rec.requests[0]
    assert str(req.url) == "https://terragent.tech/v1/meta"
    assert "authorization" not in req.headers


def test_authenticated_call_sends_bearer():
    rec = Recorder(jr(200, {"items": []}))
    make(rec).agents.list()
    assert rec.requests[0].headers["authorization"] == f"Bearer {API_KEY}"


def test_unexpected_body_is_error():
    with pytest.raises(TerragentApiError) as exc:
        make(Recorder(jr(200, {"nope": 1}))).meta()
    assert exc.value.code == "UNKNOWN_ERROR"
    with pytest.raises(TerragentApiError):
        make(Recorder(httpx.Response(200, text="<html>"))).meta()


# --- agents --------------------------------------------------------------------------------


def test_register_agent_body_and_no_retry(no_sleep):
    rec = Recorder(jr(503, error_body("INTERNAL_ERROR")), jr(200, {"id": AGENT_ID}))
    with pytest.raises(TerragentApiError):
        make(rec).agents.register(name="Bot", wallet_id=WALLET_ID, description="d")
    assert len(rec.requests) == 1 and not no_sleep
    assert rec.body() == {"name": "Bot", "description": "d", "agentType": "EXTERNAL", "walletId": WALLET_ID}


def test_register_validation():
    c = Terragent(API_KEY)
    with pytest.raises(TerragentInputError):
        c.agents.register(name="x", wallet_id=WALLET_ID)
    with pytest.raises(TerragentInputError):
        c.agents.get("not-a-uuid")


# --- propose, idempotency ------------------------------------------------------------------


def test_propose_generates_and_reuses_key_on_retry(no_sleep):
    rec = Recorder(jr(503, error_body("INTERNAL_ERROR")), jr(200, {"action": action(), "idempotentReplay": True}))
    result = make(rec).actions.propose(proposal())
    assert len(rec.requests) == 2 and len(no_sleep) == 1
    assert rec.body(0) == rec.body(1)
    assert rec.body(0)["idempotencyKey"] == result["idempotencyKey"]
    assert result["idempotentReplay"] is True
    assert rec.body(0)["intent"]["amountBaseUnits"] == "1500000"
    assert rec.body(0)["actionType"] == "TRANSFER"


def test_propose_given_key_and_error_carries_it():
    rec = Recorder(jr(409, error_body("IDEMPOTENCY_KEY_REUSED")))
    with pytest.raises(TerragentIdempotencyKeyReusedError) as exc:
        make(rec).actions.propose(proposal(), idempotency_key="invoice-42")
    assert exc.value.idempotency_key == "invoice-42"
    assert exc.value.request_id == "req_1"
    assert rec.body()["idempotencyKey"] == "invoice-42"
    assert len(rec.requests) == 1  # 409 is not retried


def test_propose_input_refusals_send_nothing():
    rec = Recorder(jr(200, {"action": action()}))
    c = make(rec)
    bad = proposal()
    bad["intent"]["amountBaseUnits"] = 1.5
    with pytest.raises(TerragentInputError, match="float"):
        c.actions.propose(bad)
    bad = proposal()
    bad["intent"]["amountBaseUnits"] = "0"
    with pytest.raises(TerragentInputError):
        c.actions.propose(bad)
    with pytest.raises(TerragentInputError, match="idempotency_key"):
        c.actions.propose(proposal(), idempotency_key="short")
    with pytest.raises(TerragentInputError, match="Unknown proposal field"):
        c.actions.propose({**proposal(), "idempotencyKey": "abcdefgh"})
    assert rec.requests == []


# --- errors --------------------------------------------------------------------------------


def test_plan_limit_error_fields():
    body = error_body(
        "PLAN_LIMIT_REACHED", "Plan limit",
        details=[
            {"path": "limit", "message": "ACTIONS_PER_MONTH"}, {"path": "plan", "message": "FREE"},
            {"path": "allowed", "message": "50"}, {"path": "used", "message": "50"},
            {"path": "periodEnd", "message": "2026-12-31T00:00:00.000Z"},
            {"path": "upgradeUrl", "message": "https://terragent.tech/pricing"},
        ],
    )  # fmt: skip
    rec = Recorder(jr(402, body))
    with pytest.raises(TerragentPlanLimitError) as exc:
        make(rec).actions.propose(proposal())
    e = exc.value
    assert (e.status, e.limit, e.plan, e.allowed, e.used) == (402, "ACTIONS_PER_MONTH", "FREE", 50, 50)
    assert e.period_end == "2026-12-31T00:00:00.000Z"
    assert e.upgrade_url == "https://terragent.tech/pricing"
    assert e.request_id == "req_1"
    assert len(rec.requests) == 1


def test_error_classes_and_request_id_header_fallback():
    with pytest.raises(TerragentAuthenticationError) as exc:
        make(Recorder(httpx.Response(401, text="<html>", headers={"x-request-id": "hdr1"}))).agents.list()
    assert exc.value.request_id == "hdr1" and exc.value.raw_body == "<html>"
    with pytest.raises(TerragentNotFoundError):
        make(Recorder(jr(404, error_body("NOT_FOUND")))).actions.get(ACTION_ID)
    with pytest.raises(TerragentValidationError) as v:
        make(Recorder(jr(400, error_body("VALIDATION_FAILED", details=[{"path": "a", "message": "b"}])))).actions.get(ACTION_ID)
    assert v.value.details == [{"path": "a", "message": "b"}]
    with pytest.raises(TerragentApiError) as u:
        make(Recorder(jr(400, error_body("SOMETHING_NEW")))).actions.get(ACTION_ID)
    assert u.value.code == "UNKNOWN_ERROR" and u.value.server_code == "SOMETHING_NEW"


def test_server_echo_of_key_is_redacted():
    rec = Recorder(jr(400, error_body("VALIDATION_FAILED", f"bad key {API_KEY}")))
    with pytest.raises(TerragentApiError) as exc:
        make(rec).actions.get(ACTION_ID)
    assert SECRET not in str(exc.value)


def test_redirect_not_followed():
    rec = Recorder(httpx.Response(302, headers={"location": "https://evil.example/"}))
    with pytest.raises(TerragentApiError, match="redirect"):
        make(rec).agents.list()
    assert len(rec.requests) == 1


# --- retries, timeouts ---------------------------------------------------------------------


def test_get_retries_429_honouring_retry_after(no_sleep):
    rec = Recorder(jr(429, error_body("RATE_LIMITED"), **{"retry-after": "3"}), jr(200, {"items": []}))
    make(rec).agents.list()
    assert len(rec.requests) == 2 and no_sleep[0] >= 3


def test_retry_after_over_a_minute_is_returned(no_sleep):
    rec = Recorder(jr(429, error_body("RATE_LIMITED"), **{"retry-after": "120"}))
    with pytest.raises(TerragentRateLimitError) as exc:
        make(rec).agents.list()
    assert exc.value.retry_after_seconds == 120 and len(rec.requests) == 1 and not no_sleep


def test_exhausted_retries_raise_last_error():
    rec = Recorder(jr(500, error_body("INTERNAL_ERROR")))
    with pytest.raises(TerragentApiError):
        make(rec, max_retries=2).agents.list()
    assert len(rec.requests) == 3


def test_4xx_not_retried():
    rec = Recorder(jr(400, error_body("VALIDATION_FAILED")))
    with pytest.raises(TerragentValidationError):
        make(rec).agents.list()
    assert len(rec.requests) == 1


def test_network_failure_retried_then_connection_error_without_key(no_sleep):
    rec = Recorder(httpx.ConnectError(f"boom {API_KEY}"))
    with pytest.raises(TerragentConnectionError) as exc:
        make(rec).agents.list()
    assert len(rec.requests) == 3 and SECRET not in str(exc.value)
    assert exc.value.__cause__ is None


def test_timeout_error_and_register_not_retried():
    rec = Recorder(httpx.ReadTimeout("slow"))
    with pytest.raises(TerragentTimeoutError) as exc:
        make(rec).agents.register(name="Bot", wallet_id=WALLET_ID)
    assert isinstance(exc.value, TerragentConnectionError) and len(rec.requests) == 1
    assert "not idempotent" in str(exc.value)


def test_propose_connection_error_carries_key():
    rec = Recorder(httpx.ConnectError("down"))
    with pytest.raises(TerragentConnectionError) as exc:
        make(rec, max_retries=1).actions.propose(proposal())
    assert len(rec.requests) == 2 and exc.value.idempotency_key == rec.body()["idempotencyKey"]


# --- list, iterate, wait_for ---------------------------------------------------------------


def test_list_query_and_iterate():
    pages = [
        jr(200, {"items": [action(), action()], "nextCursor": "c1"}),
        jr(200, {"items": [action()], "nextCursor": None}),
    ]
    rec = Recorder(*pages)
    got = list(make(rec).actions.iterate(agent_id=AGENT_ID, status="CONFIRMED", limit=2))
    assert len(got) == 3
    assert rec.requests[0].url.params["agentId"] == AGENT_ID
    assert rec.requests[0].url.params["status"] == "CONFIRMED"
    assert "cursor" not in rec.requests[0].url.params
    assert rec.requests[1].url.params["cursor"] == "c1"


def test_iterate_stops_on_repeated_cursor():
    rec = Recorder(jr(200, {"items": [], "nextCursor": "same"}))
    with pytest.raises(Exception, match="same cursor"):
        list(make(rec).actions.iterate())


def test_list_validation():
    c = Terragent(API_KEY)
    for kw in ({"limit": 0}, {"limit": 101}, {"status": "NOPE"}, {"cursor": ""}):
        with pytest.raises(TerragentInputError):
            c.actions.list(**kw)


def test_wait_for_polls_until_terminal(no_sleep):
    rec = Recorder(jr(200, action("VALIDATING")), jr(200, action("AWAITING_APPROVAL")), jr(200, action("CONFIRMED")))
    result = make(rec).actions.wait_for(ACTION_ID)
    assert result.outcome == "confirmed" and result.action["status"] == "CONFIRMED"
    assert len(rec.requests) == 3 and len(no_sleep) == 2


def test_wait_for_until_and_blocked():
    rec = Recorder(jr(200, action("AWAITING_APPROVAL")))
    assert make(rec).actions.wait_for(ACTION_ID, until="AWAITING_APPROVAL").outcome == "awaiting_approval"
    rec = Recorder(jr(200, action("READY_TO_SIGN")))
    r = make(rec).actions.wait_for(ACTION_ID, until=["AWAITING_APPROVAL", "READY_TO_SIGN"])
    assert r.outcome == "in_progress"
    rec = Recorder(jr(200, action("BLOCKED", statusReason="DESTINATION_NOT_APPROVED")))
    assert make(rec).actions.wait_for(ACTION_ID).outcome == "blocked"
    rec = Recorder(jr(200, action("SIGNING")))
    assert make(rec).actions.wait_for(ACTION_ID, until=lambda a: a["status"] == "SIGNING").outcome == "in_progress"


def test_wait_for_timeout_is_a_result(no_sleep):
    rec = Recorder(jr(200, action("VALIDATING")))
    r = make(rec).actions.wait_for(ACTION_ID, timeout=0)
    assert r.outcome == "timed_out" and len(rec.requests) == 1


def test_wait_for_validates():
    c = Terragent(API_KEY)
    with pytest.raises(TerragentInputError):
        c.actions.wait_for(ACTION_ID, poll_interval=0.01)
    with pytest.raises(TerragentInputError):
        c.actions.wait_for(ACTION_ID, until="NOPE")


# --- async ---------------------------------------------------------------------------------


async def test_async_meta_propose_retry_and_wait(no_sleep):
    rec = Recorder(jr(200, META))
    async with amake(rec) as c:
        assert (await c.meta())["chains"]
        assert "authorization" not in rec.requests[0].headers

    rec = Recorder(jr(429, error_body("RATE_LIMITED"), **{"retry-after": "2"}), jr(200, {"action": action()}))
    c = amake(rec)
    res = await c.actions.propose(proposal())
    assert rec.body(0) == rec.body(1) and res["idempotencyKey"] == rec.body(0)["idempotencyKey"]
    assert no_sleep[0] >= 2

    rec = Recorder(jr(200, action("SIMULATING")), jr(200, action("CONFIRMED")))
    assert (await amake(rec).actions.wait_for(ACTION_ID)).outcome == "confirmed"


async def test_async_errors_and_iterate():
    c = amake(Recorder(jr(402, error_body("PLAN_LIMIT_REACHED", details=[{"path": "limit", "message": "AGENTS"}]))))
    with pytest.raises(TerragentPlanLimitError) as exc:
        await c.agents.register(name="Bot", wallet_id=WALLET_ID)
    assert exc.value.limit == "AGENTS" and exc.value.request_id == "req_1"

    rec = Recorder(jr(200, {"items": [action()], "nextCursor": "x"}), jr(200, {"items": [action()]}))
    assert len([a async for a in amake(rec).actions.iterate()]) == 2
    assert SECRET not in repr(amake(rec))


async def test_async_timeout():
    rec = Recorder(httpx.ReadTimeout("slow"))
    with pytest.raises(TerragentTimeoutError):
        await amake(rec, max_retries=0).agents.list()
