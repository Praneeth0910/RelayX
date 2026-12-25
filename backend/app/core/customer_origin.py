"""Exact Origin allowlist for unsafe customer web-chat requests.

This is a request-origin check that complements CSRF validation. It is not a
CORS implementation and never trusts Host/Forwarded/X-Forwarded-* headers.
"""

from __future__ import annotations

from collections.abc import Sequence
import ipaddress
import re
from urllib.parse import urlsplit


_ALLOWED_ENVIRONMENTS = frozenset({"local", "test", "staging"})
_DOMAIN_LABEL = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")


class CustomerOriginError(ValueError):
    """Sanitized invalid or disallowed customer request Origin."""


def _normalize_origin(origin: str, *, app_env: str) -> str:
    if not isinstance(origin, str) or not origin or origin != origin.strip():
        raise CustomerOriginError("customer request Origin is invalid")
    if (
        origin.lower() == "null"
        or "," in origin
        or "?" in origin
        or "#" in origin
        or any(char.isspace() for char in origin)
    ):
        raise CustomerOriginError("customer request Origin is invalid")

    try:
        parsed = urlsplit(origin)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise CustomerOriginError("customer request Origin is invalid") from None

    if (
        scheme not in {"https", "http"}
        or not parsed.netloc
        or host is None
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
        or "*" in parsed.netloc
        or parsed.netloc.endswith(":")
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise CustomerOriginError("customer request Origin is invalid")

    if port is not None and not 1 <= port <= 65535:
        raise CustomerOriginError("customer request Origin is invalid")

    if host.endswith(".") or "%" in host:
        raise CustomerOriginError("customer request Origin is invalid")

    try:
        address = ipaddress.ip_address(host)
        is_loopback = address.is_loopback
        if isinstance(address, ipaddress.IPv6Address):
            normalized_host = f"[{host.lower()}]"
        else:
            normalized_host = host.lower()
    except ValueError:
        if ":" in host or not host.isascii():
            raise CustomerOriginError("customer request Origin is invalid") from None
        labels = host.split(".")
        if any(not _DOMAIN_LABEL.fullmatch(label) for label in labels):
            raise CustomerOriginError("customer request Origin is invalid")
        is_loopback = host.lower() == "localhost"
        normalized_host = host.lower()

    if scheme == "http" and (app_env not in {"local", "test"} or not is_loopback):
        raise CustomerOriginError("customer request Origin must use HTTPS")

    default_port = 443 if scheme == "https" else 80
    port_suffix = f":{port}" if port is not None and port != default_port else ""
    return f"{scheme}://{normalized_host}{port_suffix}"


class CustomerOriginPolicy:
    """Immutable exact-origin allowlist used before unsafe customer-chat mutations."""

    def __init__(self, allowed_origins: Sequence[str], *, app_env: str) -> None:
        if app_env not in _ALLOWED_ENVIRONMENTS:
            raise CustomerOriginError("customer Origin policy is unavailable in this environment")
        if isinstance(allowed_origins, (str, bytes)) or not allowed_origins:
            raise CustomerOriginError("customer Origin allowlist must not be empty")

        normalized: list[str] = []
        for origin in allowed_origins:
            normalized.append(_normalize_origin(origin, app_env=app_env))
        if len(normalized) != len(set(normalized)):
            raise CustomerOriginError("customer Origin allowlist contains duplicate entries")

        self._allowed_origins = frozenset(normalized)
        self._app_env = app_env

    def require_allowed(self, origin: str | None) -> None:
        """Reject missing, malformed, duplicate-combined, or unlisted Origin values."""
        if origin is None:
            raise CustomerOriginError("customer request Origin is required")
        normalized = _normalize_origin(origin, app_env=self._app_env)
        if normalized not in self._allowed_origins:
            raise CustomerOriginError("customer request Origin is not allowed")
