"""Neutral contracts shared by customer-chat API and PostgreSQL adapters.

This module deliberately depends on the service context only for static typing.
It must never import an API route or a database implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.services.customer_chat import CustomerSessionContext


@dataclass(frozen=True, slots=True)
class CustomerGrantExchangeResult:
    """Transient grant-exchange result; the cookie bearer is never repr'd."""

    context: CustomerSessionContext
    cookie_value: str = field(repr=False)


class CustomerSessionProvider(Protocol):
    """Shared grant/session/CSRF provider contract for the customer API.

    CSRF canonical serialization is owned by the provider. Callers must use
    current_csrf_token/validate_csrf_token/rotate_csrf_token and must not
    construct or concatenate token bytes themselves.
    """

    def exchange_grant(
        self,
        raw_token: str,
        *,
        now: datetime,
    ) -> CustomerGrantExchangeResult | None: ...

    def resolve_session(
        self,
        cookie_value: str | None,
        *,
        now: datetime,
        touch_idle: bool,
    ) -> CustomerSessionContext | None: ...

    def current_csrf_token(self, context: CustomerSessionContext) -> str: ...

    def validate_csrf_token(
        self,
        context: CustomerSessionContext,
        supplied_token: str,
    ) -> bool: ...

    def rotate_csrf_token(
        self,
        context: CustomerSessionContext,
        *,
        supplied_token: str,
        now: datetime,
    ) -> CustomerSessionContext | None: ...
