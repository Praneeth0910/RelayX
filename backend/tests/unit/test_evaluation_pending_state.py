"""Regression tests for the evaluation route's one-pending-proposal invariant."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.routes.evaluation import (
    _clear_pending_proposal,
    _has_pending_proposal,
    _pending_proposal_state_is_consistent,
)
from app.domain.enums import ActionType


def _session(
    *,
    action_type=None,
    reattempt=None,
    address=None,
    proposal_id=None,
    extraction=None,
):
    return SimpleNamespace(
        pending_action_type=action_type,
        pending_reattempt=reattempt,
        pending_address_correction=address,
        pending_proposal_id=proposal_id,
        pending_extraction=extraction,
    )


def test_empty_session_has_no_pending_proposal():
    session = _session()
    assert not _has_pending_proposal(session)
    assert _pending_proposal_state_is_consistent(session)


@pytest.mark.parametrize(
    ("action_type", "reattempt", "address"),
    [
        (ActionType.REATTEMPT, object(), None),
        (ActionType.ADDRESS_CORRECTION, None, object()),
    ],
)
def test_exactly_one_matching_payload_is_consistent(action_type, reattempt, address):
    session = _session(
        action_type=action_type,
        reattempt=reattempt,
        address=address,
        proposal_id=uuid4(),
        extraction=object(),
    )
    assert _has_pending_proposal(session)
    assert _pending_proposal_state_is_consistent(session)


@pytest.mark.parametrize(
    ("action_type", "reattempt", "address"),
    [
        (ActionType.REATTEMPT, None, object()),
        (ActionType.ADDRESS_CORRECTION, object(), None),
        (ActionType.REATTEMPT, object(), object()),
        (None, object(), None),
        (ActionType.ADDRESS_CORRECTION, None, object()),
    ],
)
def test_mismatched_or_ambiguous_payload_pair_fails_closed(action_type, reattempt, address):
    session = _session(
        action_type=action_type,
        reattempt=reattempt,
        address=address,
        proposal_id=uuid4(),
        extraction=object(),
    )
    assert not _pending_proposal_state_is_consistent(session)


def test_pending_proposal_requires_id_and_extraction():
    session = _session(
        action_type=ActionType.REATTEMPT,
        reattempt=object(),
        proposal_id=uuid4(),
        extraction=None,
    )
    assert not _pending_proposal_state_is_consistent(session)
    session.pending_extraction = object()
    session.pending_proposal_id = None
    assert not _pending_proposal_state_is_consistent(session)


def test_clear_pending_proposal_removes_every_pending_field():
    session = _session(
        action_type=ActionType.ADDRESS_CORRECTION,
        address=object(),
        proposal_id=uuid4(),
        extraction=object(),
    )
    _clear_pending_proposal(session)
    assert not _has_pending_proposal(session)
    assert _pending_proposal_state_is_consistent(session)
    assert session.pending_action_type is None
    assert session.pending_proposal_id is None
    assert session.pending_reattempt is None
    assert session.pending_address_correction is None
    assert session.pending_extraction is None
