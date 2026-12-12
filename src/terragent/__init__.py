"""terragent: the official Python SDK for Terragent.

An agent uses it to register itself and to **propose** financial actions. Terragent evaluates
each proposal against the owner's mandate; the owner approves and signs in their own wallet.
The SDK never handles private keys or seed phrases, and cannot create or confirm a mandate,
approve an action, or sign or submit a transaction.
"""

from ._version import SDK_VERSION
from .client import (
    ActionsResource,
    AgentsResource,
    AsyncActionsResource,
    AsyncAgentsResource,
    AsyncTerragent,
    Terragent,
    WaitForResult,
    is_terminal_status,
)
from .errors import (
    TerragentApiError,
    TerragentAuthenticationError,
    TerragentConnectionError,
    TerragentError,
    TerragentIdempotencyKeyReusedError,
    TerragentInputError,
    TerragentInsufficientScopeError,
    TerragentNotFoundError,
    TerragentPlanLimitError,
    TerragentRateLimitError,
    TerragentTimeoutError,
    TerragentValidationError,
    is_terragent_api_error,
    is_terragent_error,
)
from .proposals import generate_idempotency_key, transfer_proposal
from .types import (
    ACTION_STATUSES,
    ACTION_TYPES,
    ERROR_CODES,
    TERMINAL_ACTION_STATUSES,
    Action,
    ActionDetail,
    ActionProposal,
    Agent,
    AssetInfo,
    HealthResponse,
    MetaChain,
    MetaResponse,
    Page,
    ProposeActionResult,
)
from .units import MAX_UINT256, format_units, parse_units
from .webhooks import verify_webhook_signature

__version__ = SDK_VERSION

__all__ = [
    "ACTION_STATUSES",
    "ACTION_TYPES",
    "ERROR_CODES",
    "MAX_UINT256",
    "SDK_VERSION",
    "TERMINAL_ACTION_STATUSES",
    "Action",
    "ActionDetail",
    "ActionProposal",
    "ActionsResource",
    "Agent",
    "AgentsResource",
    "AssetInfo",
    "AsyncActionsResource",
    "AsyncAgentsResource",
    "AsyncTerragent",
    "HealthResponse",
    "MetaChain",
    "MetaResponse",
    "Page",
    "ProposeActionResult",
    "Terragent",
    "TerragentApiError",
    "TerragentAuthenticationError",
    "TerragentConnectionError",
    "TerragentError",
    "TerragentIdempotencyKeyReusedError",
    "TerragentInputError",
    "TerragentInsufficientScopeError",
    "TerragentNotFoundError",
    "TerragentPlanLimitError",
    "TerragentRateLimitError",
    "TerragentTimeoutError",
    "TerragentValidationError",
    "WaitForResult",
    "format_units",
    "generate_idempotency_key",
    "is_terminal_status",
    "is_terragent_api_error",
    "is_terragent_error",
    "parse_units",
    "transfer_proposal",
    "verify_webhook_signature",
    "__version__",
]
