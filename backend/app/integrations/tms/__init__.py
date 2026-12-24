"""TMS integration boundary: read transport and separately guarded writes.

Only this package may make HTTP requests to the external TMS. The read client
remains GET-only; shipment-changing operations use TmsWriteClient and fail
closed unless global, tenant, and action-type controls all permit dispatch.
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
    TmsWriteError,
    TmsWriteOutcomeUnknown,
    TmsWriteRejected,
)
from app.integrations.tms.rate_limit import (
    DEFAULT_TMS_RATE_LIMITER,
    SlidingWindowRateLimiter,
)
from app.integrations.tms.retry import RetryPolicy
from app.integrations.tms.schemas import (
    TmsNdrPage,
    TmsNdrRecord,
    TmsPincodeResult,
    TmsShipmentSnapshot,
)
from app.integrations.tms.write_client import (
    AddressCorrectionWriteRequest,
    ReattemptWriteRequest,
    RtoWriteRequest,
    TmsWriteAcknowledgement,
    TmsWriteClient,
)

__all__ = [
    "AddressCorrectionWriteRequest",
    "DEFAULT_TMS_RATE_LIMITER",
    "ReattemptWriteRequest",
    "RetryPolicy",
    "RtoWriteRequest",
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
    "TmsWriteAcknowledgement",
    "TmsWriteClient",
    "TmsWriteError",
    "TmsWriteOutcomeUnknown",
    "TmsWriteRejected",
]
