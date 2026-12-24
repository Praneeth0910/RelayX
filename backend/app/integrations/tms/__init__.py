"""Read-only TMS integration boundary.

Only this package may make HTTP requests to the external TMS. Write methods are
intentionally absent until Phase 3 action execution is approved and implemented.
"""

from app.integrations.tms.client import TmsClient
from app.integrations.tms.errors import (
    TmsAuthenticationError,
    TmsError,
    TmsNotFoundError,
    TmsPaginationError,
    TmsProtocolError,
    TmsRateLimitError,
    TmsRequestError,
    TmsServerError,
    TmsTransportError,
)
from app.integrations.tms.rate_limit import SlidingWindowRateLimiter
from app.integrations.tms.retry import RetryPolicy
from app.integrations.tms.schemas import (
    TmsNdrPage,
    TmsNdrRecord,
    TmsPincodeResult,
    TmsShipmentSnapshot,
)

__all__ = [
    "RetryPolicy",
    "SlidingWindowRateLimiter",
    "TmsAuthenticationError",
    "TmsClient",
    "TmsError",
    "TmsNdrPage",
    "TmsNdrRecord",
    "TmsNotFoundError",
    "TmsPaginationError",
    "TmsPincodeResult",
    "TmsProtocolError",
    "TmsRateLimitError",
    "TmsRequestError",
    "TmsServerError",
    "TmsShipmentSnapshot",
    "TmsTransportError",
]
