# terragent

The official Python SDK for [Terragent](https://terragent.tech), a financial control plane for AI agents.

Your agent uses the SDK to register itself and to **propose** financial actions. Terragent checks every proposal against a mandate the wallet owner has set, and the owner approves and signs in their own wallet. The agent never holds keys and never moves funds by itself.

> **Mainnet warning.** Terragent runs on EVM mainnets as well as their test networks. A proposal on a mainnet can lead to real funds moving once the owner approves and signs, and blockchain transactions cannot be reversed. The API and this SDK may change before 1.0. See [Status](#status).

## Get started in five minutes

You need a crypto wallet you already use, and Python 3.10 or later. Nothing to host, nothing to deploy.

**In the Terragent app** ([terragent.tech/app](https://terragent.tech/app/))

1. Sign in with your wallet, Google or GitHub.
2. Open **Wallets** and link the wallet your agent will work for.
3. Open **Developer**, create a project, then create an API key with the scopes `agents:read`, `agents:write`, `actions:read` and `actions:write`. Copy the key: it is shown once. The **Get started** part of the same page shows a code sample with your wallet id already filled in: copy that id too.

**On your computer**

4. In an empty folder:

   ```sh
   pip install terragent
   curl -O https://raw.githubusercontent.com/terragent/sdk-python/main/examples/quickstart.py
   TERRAGENT_API_KEY=your-key TERRAGENT_WALLET_ID=your-wallet-id python quickstart.py
   ```

   It checks the connection, lists the networks you can use, registers your first agent and prints its id.

**Back in the app**

5. Open **Agents**, choose the new agent and confirm a mandate for it: the assets, amounts and addresses it may use, and until when. Until you do, the agent has no authority.
6. Propose an action from your code (see [Quick start](#quick-start)). It appears under **Approvals**, where you see the exact transaction and every check. Approve it, then sign it in your own wallet.

The Free plan covers 1 agent, 50 actions a month and 1 API key. Start on a test network such as Base Sepolia before you use a mainnet.

## What the SDK does, and what it cannot do

The SDK can:

- register an agent and read the agents of your project;
- propose an action for an agent;
- read actions and wait for their outcome;
- read what the deployment supports (chains, assets, timeouts);
- convert amounts exactly between decimal strings and base units;
- verify the signature of a webhook delivery.

The SDK deliberately cannot:

- **ask for, accept or handle a private key or a seed phrase.** The only credential it takes is a developer API key. If a value that looks like a private key or a seed phrase is passed as the API key, the SDK refuses it and sends nothing;
- **create, confirm or change a mandate;**
- **approve an action;**
- **sign or submit a transaction.**

Mandates, approvals and signatures belong to the wallet owner, in their Terragent app and their wallet. An API key cannot reach the endpoints behind them, so no code built on this SDK can do them either.

| Step          | Who does it                                                                     | Where                      |
| ------------- | ------------------------------------------------------------------------------- | -------------------------- |
| **Proposal**  | Your agent                                                                      | `client.actions.propose()` |
| **Approval**  | The wallet owner, or the mandate they confirmed if it pre-authorises the action | Terragent app              |
| **Signing**   | The wallet owner                                                                | Their own wallet           |
| **Execution** | The network. Terragent then compares the transaction with what was approved     | The chain you proposed on  |

The SDK takes part in the first step only.

## Install

```sh
pip install terragent
```

Python 3.10 or later. The only dependency is [`httpx`](https://www.python-httpx.org/). The package is typed (`py.typed`) and licensed Apache-2.0.

## Before you start

The wallet owner does these in the Terragent app. The SDK cannot do them.

1. Sign in and link a wallet. Its id is shown in the code sample under **Developer**, **Get started**.
2. Create a developer project and an API key in it. The key is shown once. Give it the scopes your agent needs.
3. After your agent has registered (below), create and confirm a mandate for it. Until a mandate is confirmed the agent has no authority.

## Quick start

```python
import os

from terragent import Terragent, parse_units, transfer_proposal

client = Terragent(os.environ["TERRAGENT_API_KEY"])

# 1. Register the agent once and keep its id.
agent = client.agents.register(
    name="Invoice bot",
    description="Pays approved supplier invoices",
    wallet_id=os.environ["TERRAGENT_WALLET_ID"],
)

# 2. The wallet owner now confirms a mandate for the agent in the Terragent app.
agent = client.agents.get(agent["id"])
if agent["currentMandateId"] is None:
    raise SystemExit("No confirmed mandate yet")

# 3. Propose a transfer. Amounts are exact integers: a decimal string becomes an int.
#    84532 is Base Sepolia, a test network. Use a mainnet id such as 8453 (Base)
#    only when you mean to move real funds.
assets = client.meta()["assets"]
usdc = next(a for a in assets if a["chainId"] == 84532 and a["symbol"] == "USDC")

result = client.actions.propose(
    transfer_proposal(
        agent_id=agent["id"],
        wallet_id=agent["walletId"],
        mandate_id=agent["currentMandateId"],
        chain_id=usdc["chainId"],
        asset_id=usdc["assetId"],
        amount_base_units=parse_units("1.5", usdc["decimals"]),
        destination=os.environ["SUPPLIER_ADDRESS"],
        description="Invoice 42",
    )
)
action = result["action"]
print(action["id"], action["status"], result["idempotencyKey"])

# 4. See what the proposal needs. This only reads; nothing here approves or signs.
outcome = client.actions.wait_for(action["id"], until=["AWAITING_APPROVAL", "READY_TO_SIGN"])
if outcome.outcome == "blocked":
    print("Refused by the mandate or the risk rules:", outcome.action["statusReason"])
elif outcome.outcome == "awaiting_approval":
    print("Waiting for the owner to approve it in the Terragent app")
```

The async client has the same surface:

```python
import asyncio

from terragent import AsyncTerragent


async def main() -> None:
    async with AsyncTerragent(api_key) as client:
        meta = await client.meta()
        async for action in client.actions.iterate(status="CONFIRMED"):
            print(action["id"])


asyncio.run(main())
```

Responses are plain dicts with the API's own (camelCase) keys, typed with `TypedDict`. Arguments you pass are snake_case. `examples/quickstart.py` registers your first agent.

## Amounts

Token amounts cross the API as integers in the asset's smallest unit. In your code they are `int`. They are never `float`, because floating point cannot represent decimal amounts exactly.

```python
from terragent import format_units, parse_units

parse_units("1.5", 6)  # 1500000
format_units(1500000, 6)  # "1.5"

parse_units("0.0000001", 6)  # raises: more decimal places than the asset has
parse_units("1e6", 6)  # raises: no exponents, signs or separators
parse_units(1.5, 6)  # raises: a float is refused
```

Both functions are exact and never round. `amount_base_units` accepts an `int` or a base-unit integer string; a `float` is rejected with a `TerragentInputError` before anything is sent. Take an asset's `decimals` from `client.meta()`. Amounts in responses (`action["intent"]["amountBaseUnits"]`) are base-unit strings: convert one with `int(...)`.

## Action lifecycle

`propose` returns an action. Read `action["status"]` to see where it stands. An action only moves forward, and only Terragent, the wallet owner and the network move it.

| Status                 | Meaning                                                                               |
| ---------------------- | ------------------------------------------------------------------------------------- |
| `DRAFT`, `PROPOSED`    | Received, not yet evaluated.                                                          |
| `VALIDATING`           | Being checked against the mandate and the risk rules.                                 |
| `SIMULATING`           | Terragent built the transaction from your intent and is simulating it.                |
| `BLOCKED`              | Final. The mandate or the risk rules refused it.                                      |
| `AWAITING_APPROVAL`    | The owner has to approve it in the Terragent app.                                     |
| `APPROVED`             | The owner approved it. The checks run again before signing.                           |
| `READY_TO_SIGN`        | Approved, or pre-authorised by the mandate. The owner has to sign it in their wallet. |
| `SIGNING`              | The owner's wallet has been asked to sign.                                            |
| `SUBMITTED`            | The wallet sent the transaction and Terragent matched it with what was approved.      |
| `PENDING_CONFIRMATION` | Waiting for block confirmations.                                                      |
| `CONFIRMED`            | Final. The transaction is confirmed on chain.                                         |
| `FAILED`               | Final. The transaction failed, or did not match what was approved.                    |
| `REJECTED`             | Final. The owner rejected it.                                                         |
| `EXPIRED`              | Final. A waiting period ran out.                                                      |
| `CANCELLED`            | Final. It was cancelled, or the wallet prompt was declined.                           |
| `REVOKED`              | Final. The authority behind it was withdrawn while it waited.                         |

- **A blocked proposal is a result, not an error.** Nothing is raised: the action's status becomes `BLOCKED`, and `statusReason`, `policyEvaluations` and `riskAssessments` say why.
- **`EXPIRED` after `SIGNING` is not proof that nothing was sent.** Look at `action["execution"]` before proposing the same transfer again.
- **Every action needs the owner's wallet signature**, including one the mandate pre-authorises.
- `TERMINAL_ACTION_STATUSES` and `is_terminal_status(status)` tell you which statuses are final.

### Waiting for an outcome

`wait_for` polls `actions.get` until the action reaches a final status, until `until` matches, or until `timeout` seconds elapse. It returns a `WaitForResult(outcome, action)` and does not raise on a timeout.

```python
result = client.actions.wait_for(
    action_id,
    until=["AWAITING_APPROVAL", "READY_TO_SIGN"],  # optional: a status, a list, or a function
    timeout=60,  # seconds, default 60
    poll_interval=2,  # seconds, default 2, minimum 0.1
)
# result.outcome: blocked, awaiting_approval, confirmed, failed, rejected, expired,
# cancelled, revoked, in_progress (until matched, still moving) or timed_out.
```

Without `until`, `wait_for` stops only at a final status. Approval and signing are done by a person, so that can take minutes: choose `timeout` to suit, or stop early with `until` and check again later with `actions.get`.

## Idempotency

A proposal carries an idempotency key. Terragent creates one action per key: if it sees the same key with the same proposal again, it returns the first action with `idempotentReplay: True`.

- If you pass no key, the SDK generates a random one and returns it as `result["idempotencyKey"]`. It is also set on any error raised after the request was started (`error.idempotency_key`), so you can repeat the proposal safely after a timeout or a network failure.
- The SDK's own retries always reuse the same key and the same body.
- To be safe across a crash of your process, generate the key yourself, store it with the payment you intend to make, then propose:

  ```python
  from terragent import generate_idempotency_key

  key = generate_idempotency_key()
  save_intent(invoice=42, idempotency_key=key)  # your storage
  client.actions.propose(proposal, idempotency_key=key)
  ```

- A key is 8 to 128 characters from letters, digits, dot, underscore, colon and hyphen, so a stable name such as `invoice-42` also works.
- Using a key again for a different proposal raises `TerragentIdempotencyKeyReusedError`.

Agent registration has no idempotency key. It is never retried automatically; after a network failure, check `client.agents.list()` before registering again.

## Errors

Every error the SDK raises extends `TerragentError`, and carries `request_id` (the server's request id, or `None` when no response arrived).

| Class                                | When                                                                                                                              |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `TerragentInputError`                | An argument was rejected before anything was sent: a malformed API key, a `float` amount, an invalid idempotency key.             |
| `TerragentApiError`                  | The API answered with an error. Subclasses below.                                                                                 |
| `TerragentAuthenticationError`       | `UNAUTHENTICATED`: the API did not accept the key.                                                                                |
| `TerragentInsufficientScopeError`    | `INSUFFICIENT_SCOPE`: the key lacks the scope the call needs.                                                                     |
| `TerragentValidationError`           | `VALIDATION_FAILED`: see `details` for the fields.                                                                                |
| `TerragentRateLimitError`            | `RATE_LIMITED`: see `retry_after_seconds`.                                                                                        |
| `TerragentIdempotencyKeyReusedError` | `IDEMPOTENCY_KEY_REUSED`: the key was used for a different proposal.                                                              |
| `TerragentNotFoundError`             | `NOT_FOUND`: no such resource, or it belongs to someone else.                                                                     |
| `TerragentPlanLimitError`            | `PLAN_LIMIT_REACHED` (HTTP 402): the plan does not allow it. See `limit`, `plan`, `allowed`, `used`, `period_end`, `upgrade_url`. |
| `TerragentConnectionError`           | No response was received.                                                                                                         |
| `TerragentTimeoutError`              | No response within the timeout. A subclass of `TerragentConnectionError`.                                                         |

A `TerragentApiError` carries `status`, `code` (one of `ERROR_CODES`, or `"UNKNOWN_ERROR"`), `server_code`, `message`, `request_id`, `details` (a list of `{"path", "message"}`), `retryable`, `retry_after_seconds`, `method`, `path` and `raw_body` (the start of a body that was not a Terragent error).

```python
from terragent import (
    TerragentApiError,
    TerragentConnectionError,
    TerragentPlanLimitError,
    TerragentRateLimitError,
    TerragentValidationError,
)

try:
    client.actions.propose(proposal)
except TerragentValidationError as error:
    for detail in error.details:
        print(detail["path"], detail["message"])
except TerragentPlanLimitError as error:
    print(f"{error.limit}: {error.used}/{error.allowed} on {error.plan}. Upgrade: {error.upgrade_url}")
except TerragentRateLimitError as error:
    print(f"Rate limited. Retry after {error.retry_after_seconds or 'a while'} s")
except TerragentConnectionError as error:
    pass  # Nothing came back. Propose again with error.idempotency_key to be safe.
except TerragentApiError as error:
    print(error.code, error.status, error, error.request_id)
```

No error contains the API key. Messages and anything the server sent are redacted first, and a network error is re-raised without the original exception, which could carry request headers.

## Retries and timeouts

The SDK retries only what is safe to repeat.

| Request                                                                     | Retried automatically              |
| --------------------------------------------------------------------------- | ---------------------------------- |
| Any `GET` (`health`, `meta`, `agents.list/get`, `actions.get/list/iterate`) | Yes                                |
| `actions.propose`                                                           | Yes, with the same idempotency key |
| `agents.register`                                                           | Never                              |

A safe request is retried after a network failure, a timeout, HTTP 429 or HTTP 5xx. No other 4xx is retried. There are at most `max_retries` retries (default 2, so three attempts), with exponential backoff and jitter: 0.25 to 0.5 s, then 0.5 to 1 s, doubling up to 8 s. If the response has a `Retry-After` header the SDK waits at least that long; if it is longer than 60 seconds the error is raised at once with `retry_after_seconds` set.

`timeout` (default 20 seconds) applies to each attempt, including reading the body. Every method also takes `request_timeout=` for a single call. The SDK never follows redirects, so the API key is never sent to an address other than `base_url`.

## Pagination

`actions.list` returns one page, `{"items": [...], "nextCursor": ...}`. `actions.iterate` follows `nextCursor` for you (a generator on the sync client, an async generator on the async client).

```python
page = client.actions.list(agent_id=agent_id, status="CONFIRMED", limit=50)

for action in client.actions.iterate(agent_id=agent_id):
    print(action["id"], action["status"])
```

`limit` is the page size, 1 to 100. `agents.list` returns every agent of the project as `{"items": [...]}`.

## Webhooks

Terragent signs each webhook delivery with the header `Terragent-Signature: t=<unix seconds>,v1=<hex>`, where `v1` is HMAC-SHA256 over `"<t>.<raw body>"` keyed with your endpoint's signing secret. Verify the raw body before you parse it:

```python
from terragent import verify_webhook_signature

ok = verify_webhook_signature(
    payload=raw_body,  # str or bytes, exactly as received
    header=request.headers["Terragent-Signature"],
    secret=os.environ["TERRAGENT_WEBHOOK_SECRET"],
    tolerance_seconds=300,  # default
)
if not ok:
    return 400
```

It returns `False` for a missing, malformed, stale or wrong signature. The comparison is constant time, several `v1` values are accepted (during secret rotation), and unknown schemes are ignored. Do not re-serialise the JSON before verifying: the signature covers the exact bytes.

## Configuration

```python
client = Terragent(
    api_key,  # required: tg_test_...
    base_url="https://terragent.tech",  # default; https only (http for localhost)
    timeout=20.0,  # seconds per attempt
    max_retries=2,
    http_client=None,  # optional: your own httpx.Client (AsyncClient for AsyncTerragent)
)
```

Use the client as a context manager (`with` / `async with`) or call `close()` / `aclose()` to release connections.

## Keeping the API key safe

- The key is sent only in the `Authorization: Bearer` header, only to `base_url`, and not to the public endpoints (`health`, `meta`).
- It is validated locally. Anything that is not a `tg_test_...` key is refused before a request is made.
- It never appears in an error, `repr(client)`, `str(client)` or `client.to_dict()`. `client.api_key_prefix` gives the non-secret identifier shown in the developer dashboard.
- The SDK does not log.
- Keep the key on a server. A key acts for the project owner and can never do more than a confirmed mandate allows.

## API summary

| Method                                                          | Request                           | Scope           |
| --------------------------------------------------------------- | --------------------------------- | --------------- |
| `client.health()`                                               | `GET /v1/health`                  | none (public)   |
| `client.meta()`                                                 | `GET /v1/meta`                    | none (public)   |
| `client.agents.register(name=, wallet_id=, description=)`       | `POST /v1/agents`                 | `agents:write`  |
| `client.agents.list()`                                          | `GET /v1/agents`                  | `agents:read`   |
| `client.agents.get(id)`                                         | `GET /v1/agents/:id`              | `agents:read`   |
| `client.actions.propose(proposal, idempotency_key=)`            | `POST /v1/actions`                | `actions:write` |
| `client.actions.get(id)`                                        | `GET /v1/actions/:id`             | `actions:read`  |
| `client.actions.list(agent_id=, status=, limit=, cursor=)`      | `GET /v1/actions`                 | `actions:read`  |
| `client.actions.iterate(agent_id=, status=, limit=)`            | `GET /v1/actions`, page by page   | `actions:read`  |
| `client.actions.wait_for(id, until=, timeout=, poll_interval=)` | `GET /v1/actions/:id`, repeatedly | `actions:read`  |

Helpers: `transfer_proposal`, `parse_units`, `format_units`, `generate_idempotency_key`, `is_terminal_status`, `is_terragent_error`, `is_terragent_api_error`, `verify_webhook_signature`. Constants: `ACTION_STATUSES`, `TERMINAL_ACTION_STATUSES`, `ACTION_TYPES`, `ERROR_CODES`, `MAX_UINT256`, `SDK_VERSION`.

An agent registered with an API key is always an `EXTERNAL` agent. An API key sees only the agents of its own project and can propose only for them.

## Status

- **Version 0.1.0, pre-release.** The API and this SDK may change before 1.0. Pin the version you use.
- **Mirrors the TypeScript SDK** (`@terragent/sdk`): the same endpoints, refusals, errors and retry rules.
- **API keys begin with `tg_test_`.** That is a historical prefix, not a statement about the network: a key works on every network the deployment has enabled, mainnets included.
- **Transfers only.** `SWAP` is a named action type that cannot be executed yet; `client.meta()["actionTypes"]` says which types are executable.
- **Real funds.** On a mainnet, an approved and signed action moves real funds, and blockchain transactions cannot be reversed. Start on a test network, then with small amounts.
- **No third-party audit** has been carried out.
- **Plans and limits.** See [terragent.tech/pricing](https://terragent.tech/pricing). When an account reaches a limit of its plan the API answers `402 PLAN_LIMIT_REACHED` and the SDK raises `TerragentPlanLimitError`.
- **Licence:** Apache-2.0. See `LICENSE`.
