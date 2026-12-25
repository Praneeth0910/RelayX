"""Public contract tests for the session-bound pending proposal projection."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.conversation import SupportedLanguage, TextScript
from app.domain.enums import ConversationStatus
from app.schemas.customer_chat import CustomerConversationView, CustomerPendingProposal


def test_pending_proposal_projection_is_opaque_and_pii_minimal() -> None:
    expires_at = datetime.now(UTC) + timedelta(minutes=15)
    proposal = CustomerPendingProposal(
        proposal_id=uuid4(),
        status="PENDING",
        expires_at=expires_at,
    )

    assert set(proposal.model_dump()) == {"proposal_id", "status", "expires_at"}
    assert proposal.status == "PENDING"
    assert proposal.expires_at == expires_at


@pytest.mark.parametrize("status", ["CONFIRMED", "EXPIRED", "CANCELLED", "SUPERSEDED"])
def test_non_pending_states_are_not_projected_as_confirmable_proposals(status: str) -> None:
    with pytest.raises(ValidationError):
        CustomerPendingProposal(
            proposal_id=uuid4(),
            status=status,
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )


def test_pending_proposal_requires_timezone_aware_expiry() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        CustomerPendingProposal(
            proposal_id=uuid4(),
            status="PENDING",
            expires_at=datetime(2026, 12, 25, 13, 0, 0),
        )


def test_conversation_response_keeps_proposal_optional_for_existing_sessions() -> None:
    conversation = CustomerConversationView(
        id=uuid4(),
        status=ConversationStatus.ACTIVE,
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        started_at=datetime.now(UTC),
        last_message_at=None,
        opted_out=False,
        pending_prompt=None,
    )

    assert conversation.pending_proposal is None
    assert "pending_proposal" in conversation.model_dump()
