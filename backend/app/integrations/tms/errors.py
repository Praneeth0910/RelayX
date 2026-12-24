"""Sanitized error taxonomy for the read-only TMS integration."""

from __future__ import annotations


class TmsError(RuntimeError):
    """Base class for TMS integration failures safe to surface to application logs."""


class TmsTransportError(TmsError):
    """The read request could not complete at the HTTP transport layer."""

    def __init__(self, error_type: str) -> None:
        self.error_type = error_type
        super().__init__(f"TMS transport failure ({error_type})")


class TmsProtocolError(TmsError):
    """The provider response was malformed or violated the expected contract."""


class TmsPaginationError(TmsError):
    """The provider returned a looping or unbounded pagination sequence."""


class TmsAuthenticationError(TmsError):
    """The provider rejected the tenant's TMS credential."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"TMS authentication failed (HTTP {status_code})")


class TmsNotFoundError(TmsError):
    """The requested TMS resource does not exist."""

    def __init__(self) -> None:
        super().__init__("TMS resource not found (HTTP 404)")


class TmsRequestError(TmsError):
    """The provider rejected a read request with a non-retryable status."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"TMS request failed (HTTP {status_code})")


class TmsServerError(TmsError):
    """The provider returned a server-side error after bounded retries."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"TMS server error (HTTP {status_code})")


class TmsRateLimitError(TmsError):
    """The provider rate limit could not be satisfied within the retry budget."""

    def __init__(self, retry_after_seconds: float | None) -> None:
        self.retry_after_seconds = retry_after_seconds
        suffix = (
            f"; retry after {retry_after_seconds:g}s"
            if retry_after_seconds is not None
            else ""
        )
        super().__init__(f"TMS rate limit exceeded{suffix}")
