"""Pure action transition rules for the durable execution lifecycle."""

from dataclasses import dataclass
from types import MappingProxyType

from app.domain.enums import ActionStatus


class InvalidActionTransition(ValueError):
    """Raised when an action transition violates ADR-002."""


@dataclass(frozen=True, slots=True)
class ActionTransitionEvidence:
    """Evidence required for transitions with external side-effect implications."""

    positive_provider_evidence: bool = False
    definitive_rejection: bool = False
    no_effect_proven: bool = False
    endpoint_retry_safe: bool = False
    same_idempotency_key: bool = False
    same_payload: bool = False
    human_approved: bool = False

    @property
    def safe_to_retry(self) -> bool:
        return (
            self.no_effect_proven
            and self.endpoint_retry_safe
            and self.same_idempotency_key
            and self.same_payload
        )

    @property
    def same_logical_action(self) -> bool:
        return self.same_idempotency_key and self.same_payload


_ALLOWED_TRANSITIONS = MappingProxyType(
    {
        ActionStatus.PENDING: frozenset(
            {
                ActionStatus.DISPATCHING,
                ActionStatus.UNKNOWN_OUTCOME,
                ActionStatus.HUMAN_REVIEW,
                ActionStatus.CANCELLED,
            }
        ),
        ActionStatus.DISPATCHING: frozenset(
            {
                ActionStatus.ACCEPTED,
                ActionStatus.REJECTED,
                ActionStatus.RETRY_SCHEDULED,
                ActionStatus.UNKNOWN_OUTCOME,
                ActionStatus.HUMAN_REVIEW,
            }
        ),
        ActionStatus.RETRY_SCHEDULED: frozenset(
            {
                ActionStatus.DISPATCHING,
                ActionStatus.UNKNOWN_OUTCOME,
                ActionStatus.HUMAN_REVIEW,
                ActionStatus.CANCELLED,
            }
        ),
        ActionStatus.UNKNOWN_OUTCOME: frozenset(
            {
                ActionStatus.RECONCILING,
                ActionStatus.HUMAN_REVIEW,
            }
        ),
        ActionStatus.RECONCILING: frozenset(
            {
                ActionStatus.ACCEPTED,
                ActionStatus.RETRY_SCHEDULED,
                ActionStatus.HUMAN_REVIEW,
            }
        ),
        ActionStatus.REJECTED: frozenset({ActionStatus.HUMAN_REVIEW}),
        ActionStatus.HUMAN_REVIEW: frozenset(
            {
                ActionStatus.ACCEPTED,
                ActionStatus.RETRY_SCHEDULED,
            }
        ),
    }
)


def transition_action(
    current: ActionStatus | str,
    target: ActionStatus | str,
    *,
    evidence: ActionTransitionEvidence | None = None,
) -> ActionStatus:
    """Validate a durable action transition.

    UNKNOWN_OUTCOME cannot jump directly to dispatch. Reconciliation must
    establish positive evidence or prove that a same-key/same-payload retry is
    safe for that specific endpoint.
    """
    try:
        source = ActionStatus(current)
        destination = ActionStatus(target)
    except ValueError as exc:
        raise InvalidActionTransition("unknown action status") from exc

    if source == destination:
        return source

    proof = evidence or ActionTransitionEvidence()
    if destination not in _ALLOWED_TRANSITIONS.get(source, frozenset()):
        raise InvalidActionTransition(
            f"transition {source.value} -> {destination.value} is not allowed"
        )

    if destination == ActionStatus.ACCEPTED and not proof.positive_provider_evidence:
        raise InvalidActionTransition("ACCEPTED requires positive provider evidence")
    if destination == ActionStatus.REJECTED and not proof.definitive_rejection:
        raise InvalidActionTransition("REJECTED requires a definitive provider rejection")
    if destination == ActionStatus.RETRY_SCHEDULED:
        if not proof.safe_to_retry:
            raise InvalidActionTransition(
                "retry requires proven no-effect, endpoint safety, and identical action data"
            )
        if source == ActionStatus.HUMAN_REVIEW and not proof.human_approved:
            raise InvalidActionTransition("manual retry requires explicit human approval")
    if source == ActionStatus.RETRY_SCHEDULED and destination == ActionStatus.DISPATCHING:
        if not proof.same_logical_action:
            raise InvalidActionTransition(
                "scheduled retry must reuse the same idempotency key and payload"
            )

    return destination
