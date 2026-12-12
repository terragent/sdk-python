"""Typed shapes of the API. Responses are plain dicts with the API's own (camelCase) keys."""

from __future__ import annotations

from typing import Literal, TypedDict

ERROR_CODES: tuple[str, ...] = (
    "VALIDATION_FAILED",
    "UNAUTHENTICATED",
    "FORBIDDEN",
    "INSUFFICIENT_SCOPE",
    "CSRF_REJECTED",
    "NOT_FOUND",
    "CONFLICT",
    "IDEMPOTENCY_KEY_REUSED",
    "INVALID_STATE",
    "PAYLOAD_HASH_MISMATCH",
    "CHALLENGE_INVALID",
    "SIGNATURE_INVALID",
    "RATE_LIMITED",
    "CHAIN_UNAVAILABLE",
    "TRANSACTION_NOT_FOUND",
    "TRANSACTION_MISMATCH",
    "UNSUPPORTED",
    "INTERNAL_ERROR",
    "PLAN_LIMIT_REACHED",
)

ACTION_TYPES: tuple[str, ...] = ("TRANSFER", "SWAP")

ACTION_STATUSES: tuple[str, ...] = (
    "DRAFT",
    "PROPOSED",
    "VALIDATING",
    "BLOCKED",
    "SIMULATING",
    "AWAITING_APPROVAL",
    "APPROVED",
    "READY_TO_SIGN",
    "SIGNING",
    "SUBMITTED",
    "PENDING_CONFIRMATION",
    "CONFIRMED",
    "FAILED",
    "EXPIRED",
    "CANCELLED",
    "REJECTED",
    "REVOKED",
)

#: Statuses an action never leaves.
TERMINAL_ACTION_STATUSES: tuple[str, ...] = (
    "BLOCKED",
    "CONFIRMED",
    "FAILED",
    "EXPIRED",
    "CANCELLED",
    "REJECTED",
    "REVOKED",
)

ActionStatus = Literal[
    "DRAFT", "PROPOSED", "VALIDATING", "BLOCKED", "SIMULATING", "AWAITING_APPROVAL",
    "APPROVED", "READY_TO_SIGN", "SIGNING", "SUBMITTED", "PENDING_CONFIRMATION",
    "CONFIRMED", "FAILED", "EXPIRED", "CANCELLED", "REJECTED", "REVOKED",
]  # fmt: skip
ActionType = Literal["TRANSFER", "SWAP"]
PlanId = Literal["FREE", "PRO", "BUSINESS"]
PlanLimitKind = Literal["ACTIONS_PER_MONTH", "AGENTS", "API_KEYS"]


class ErrorDetail(TypedDict):
    path: str
    message: str


class ItemList(TypedDict):
    items: list[dict]  # type: ignore[type-arg]


class HealthResponse(TypedDict):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    time: str
    checks: dict[str, str]


class NativeCurrency(TypedDict):
    symbol: str
    name: str
    decimals: int


class MetaChain(TypedDict):
    chainId: int
    caip2: str
    name: str
    family: str
    environment: Literal["testnet", "mainnet"]
    availability: str
    nativeCurrency: NativeCurrency
    explorerUrl: str
    confirmationsRequired: int
    executable: bool
    unavailableReasons: list[str]


class AssetInfo(TypedDict):
    assetId: str
    chainId: int
    kind: Literal["NATIVE", "ERC20"]
    symbol: str
    name: str
    decimals: int
    contractAddress: str | None
    isTestAsset: bool


class MetaResponse(TypedDict):
    apiVersion: str
    environment: str
    mainnetEnabled: bool
    chains: list[MetaChain]
    assets: list[AssetInfo]
    roadmapNetworks: list[dict]  # type: ignore[type-arg]
    actionTypes: list[dict]  # type: ignore[type-arg]
    simulation: dict  # type: ignore[type-arg]
    researchSummary: dict  # type: ignore[type-arg]
    timeouts: dict[str, int]


class Agent(TypedDict):
    id: str
    name: str
    description: str
    avatar: str
    agentType: str
    status: Literal["ACTIVE", "PAUSED", "REVOKED"]
    approvalMode: Literal["MANUAL", "BOUNDED_AUTONOMOUS"]
    walletId: str
    currentMandateId: str | None
    configurationVersion: int
    developerProjectId: str | None
    lastActiveAt: str | None
    createdAt: str
    updatedAt: str


class ActionIntent(TypedDict):
    description: str
    assetId: str
    amountBaseUnits: str
    destination: str


class Action(TypedDict):
    id: str
    agentId: str
    agentName: str
    walletId: str
    mandateId: str
    actionType: ActionType
    chainId: int
    intent: ActionIntent
    asset: dict | None  # type: ignore[type-arg]
    amountFormatted: str | None
    status: ActionStatus
    statusReason: str | None
    payloadHash: str | None
    correlationId: str
    stateExpiresAt: str | None
    submittedByType: Literal["USER", "API_KEY"]
    createdAt: str
    updatedAt: str


class ActionDetail(Action):
    """An action with its checks, simulations, approval and execution."""

    transactionRequest: dict | None  # type: ignore[type-arg]
    decodedTransaction: dict | None  # type: ignore[type-arg]
    policyEvaluations: list[dict]  # type: ignore[type-arg]
    riskAssessments: list[dict]  # type: ignore[type-arg]
    simulations: list[dict]  # type: ignore[type-arg]
    approval: dict | None  # type: ignore[type-arg]
    execution: dict | None  # type: ignore[type-arg]


class Page(TypedDict):
    items: list[Action]
    nextCursor: str | None


class _TransferIntentRequired(TypedDict):
    assetId: str
    amountBaseUnits: str
    destination: str


class TransferIntent(_TransferIntentRequired, total=False):
    description: str


class ActionProposal(TypedDict):
    """A validated proposal, in wire form. Build one with `transfer_proposal`."""

    agentId: str
    walletId: str
    mandateId: str
    actionType: ActionType
    chainId: int
    intent: TransferIntent


class ProposeActionResult(TypedDict):
    action: ActionDetail
    idempotentReplay: bool
    idempotencyKey: str
