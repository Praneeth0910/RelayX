"""Outbound voice fallback for no‑reply NDR cases.

This router is intentionally opt‑in and disabled by default;
it is mounted only when a telephony vendor is explicitly approved.
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Request, status

from app.integrations.voice.__init__ import (
    DisabledOutboundVoiceProvider,
    OutboundVoiceRequest,
    OutboundVoiceResult,
)

router = APIRouter(prefix="/api/v1/voice", tags=["voice"])


@router.post(
    "/fallback",
    response_model=OutboundVoiceResult,
    status_code=status.HTTP_200_OK,
    responses={
        400: {"description": "Invalid request data"},
        422: {"description": "Validation error"},
    },
)
def place_voice_fallback(
    request: Request,
    payload: OutboundVoiceRequest = Body(...),
) -> OutboundVoiceResult:
    """Place a single outbound voice fallback call.

    The default provider (`DisabledOutboundVoiceProvider`) suppresses the call
    and returns a suppression reason; an approved vendor would implement
    `OutboundVoiceProvider.place_call` instead.
    """
    provider = getattr(request.app.state, "voice_provider", None)
    if provider is None:
        provider = DisabledOutboundVoiceProvider()
    result = provider.place_call(payload)
    return result
