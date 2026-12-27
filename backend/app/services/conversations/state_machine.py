"""Pure conversation transition rules aligned with ADR-004."""

from types import MappingProxyType

from app.domain.enums import ConversationStatus


class InvalidConversationTransition(ValueError):
    """Raised when a conversation transition violates ADR-004."""


ACTIVE_STATUSES = frozenset(
    {
        ConversationStatus.NDR_RECEIVED,
        ConversationStatus.CONTACT_PENDING,
        ConversationStatus.ACTIVE,
        ConversationStatus.REMINDER_SENT,
        ConversationStatus.NEEDS_CLARIFICATION,
        ConversationStatus.AWAITING_CONFIRMATION,
        ConversationStatus.ACTION_PENDING,
        ConversationStatus.HUMAN_QUEUE,
        ConversationStatus.HUMAN_ACTIVE,
    }
)
TERMINAL_STATUSES = frozenset(
    {
        ConversationStatus.RESOLVED,
        ConversationStatus.CLOSED_REFUSED,
        ConversationStatus.OPTED_OUT,
    }
)

_ALLOWED_TRANSITIONS = MappingProxyType(
    {
        ConversationStatus.NDR_RECEIVED: frozenset(
            {ConversationStatus.CONTACT_PENDING, ConversationStatus.HUMAN_QUEUE}
        ),
        ConversationStatus.CONTACT_PENDING: frozenset(
            {
                ConversationStatus.ACTIVE,
                ConversationStatus.REMINDER_SENT,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.ACTIVE: frozenset(
            {
                ConversationStatus.NEEDS_CLARIFICATION,
                ConversationStatus.AWAITING_CONFIRMATION,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.REMINDER_SENT: frozenset(
            {
                ConversationStatus.ACTIVE,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.NEEDS_CLARIFICATION: frozenset(
            {
                ConversationStatus.ACTIVE,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.AWAITING_CONFIRMATION: frozenset(
            {
                ConversationStatus.ACTIVE,
                ConversationStatus.ACTION_PENDING,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.ACTION_PENDING: frozenset(
            {
                ConversationStatus.RESOLVED,
                ConversationStatus.HUMAN_QUEUE,
            }
        ),
        ConversationStatus.HUMAN_QUEUE: frozenset({ConversationStatus.HUMAN_ACTIVE}),
        ConversationStatus.HUMAN_ACTIVE: frozenset(
            {
                ConversationStatus.ACTIVE,
                ConversationStatus.RESOLVED,
                ConversationStatus.CLOSED_REFUSED,
            }
        ),
    }
)


def transition_conversation(
    current: ConversationStatus | str,
    target: ConversationStatus | str,
    *,
    reminder_count: int = 0,
    operator_release: bool = False,
) -> ConversationStatus:
    """Validate a transition; repeated states are idempotent no-ops.

    OPTED_OUT is a safety exit from any non-terminal conversation. It does not
    cancel or rewrite the independent Action lifecycle.
    """
    try:
        source = ConversationStatus(current)
        destination = ConversationStatus(target)
    except ValueError as exc:
        raise InvalidConversationTransition("unknown conversation status") from exc

    if reminder_count < 0:
        raise ValueError("reminder_count cannot be negative")
    if source == destination:
        return source
    if source in TERMINAL_STATUSES:
        raise InvalidConversationTransition(
            f"terminal conversation state {source.value} cannot transition"
        )
    if destination == ConversationStatus.OPTED_OUT:
        return destination

    if destination not in _ALLOWED_TRANSITIONS.get(source, frozenset()):
        raise InvalidConversationTransition(
            f"transition {source.value} -> {destination.value} is not allowed"
        )
    if destination == ConversationStatus.REMINDER_SENT and reminder_count >= 1:
        raise InvalidConversationTransition("only one reminder is permitted")
    if (
        source == ConversationStatus.HUMAN_ACTIVE
        and destination == ConversationStatus.ACTIVE
        and not operator_release
    ):
        raise InvalidConversationTransition("human takeover requires an explicit operator release")
    return destination
