"""Provider-neutral outbound voice fallback interface for no-reply NDR cases.

Bonus capability per Dellivery NDR Rescue brief: trigger at most one polite
outbound voice call only after the customer has not replied to the initial
message and the single reminder, and NEVER when the customer has opted out
(STOP) or is under active human ownership.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

VoiceLanguage = Literal["en", "hi", "hinglish", "ta"]
VoiceCallStatus = Literal["QUEUED", "SUPPRESSED", "COMPLETED", "FAILED"]


@dataclass(frozen=True, slots=True)
class OutboundVoiceRequest:
    """Minimal PII-safe request to trigger a single voice fallback attempt."""

    tenant_id: UUID
    conversation_id: UUID
    language: VoiceLanguage
    reason_code: str
    idempotency_key: str
    customer_opted_out: bool
    human_owner_active: bool
    reminder_count: int


@dataclass(frozen=True, slots=True)
class OutboundVoiceResult:
    """Observed result of a voice fallback request."""

    status: VoiceCallStatus
    provider_call_id: str | None = None
    suppression_reason: str | None = None


class OutboundVoiceProvider(Protocol):
    """Protocol implemented by approved telephony vendors (disabled by default)."""

    def place_call(self, request: OutboundVoiceRequest) -> OutboundVoiceResult: ...


def evaluate_voice_eligibility(request: OutboundVoiceRequest) -> str | None:
    """Return a suppression reason if the voice fallback MUST NOT be placed."""
    if request.customer_opted_out:
        return "CUSTOMER_OPTED_OUT"
    if request.human_owner_active:
        return "HUMAN_OWNER_ACTIVE"
    if request.reminder_count < 1:
        return "REMINDER_NOT_YET_SENT"
    if not request.idempotency_key.strip():
        return "MISSING_IDEMPOTENCY_KEY"
    return None


class DisabledOutboundVoiceProvider:
    """Fail-closed default provider used until a telephony vendor is approved."""

    def place_call(self, request: OutboundVoiceRequest) -> OutboundVoiceResult:
        reason = evaluate_voice_eligibility(request) or "VOICE_PROVIDER_DISABLED"
        return OutboundVoiceResult(status="SUPPRESSED", suppression_reason=reason)
