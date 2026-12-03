"""Unit tests: request and decision contracts, boundaries and rejection of unknown fields."""

import pytest
from pydantic import ValidationError

from app.contracts import DecisionBody, ProposedAction, RequestCreate, WorkflowStatus

VALID = {
    "tenant_id": "learning-lab",
    "caller_id": "requester-1",
    "purpose": "Refund a duplicate card charge",
    "action_type": "issue_refund",
    "subject_ref": "acct-1042",
    "amount_cents": 1200,
    "reason": "Customer was charged twice.",
}


def test_valid_request_defaults_to_usd_and_no_simulation():
    body = RequestCreate.model_validate(VALID)
    assert body.currency == "USD"
    assert body.simulation == "none"
    assert body.deadline_seconds == 10.0


@pytest.mark.parametrize(
    "amount,ok", [(0, False), (1, True), (100_000_000, True), (100_000_001, False)]
)
def test_amount_boundaries(amount, ok):
    if ok:
        RequestCreate.model_validate({**VALID, "amount_cents": amount})
    else:
        with pytest.raises(ValidationError):
            RequestCreate.model_validate({**VALID, "amount_cents": amount})


@pytest.mark.parametrize("deadline,ok", [(0, False), (0.1, True), (30, True), (30.5, False)])
def test_deadline_boundaries(deadline, ok):
    if ok:
        RequestCreate.model_validate({**VALID, "deadline_seconds": deadline})
    else:
        with pytest.raises(ValidationError):
            RequestCreate.model_validate({**VALID, "deadline_seconds": deadline})


def test_subject_reference_must_be_pseudonymous_pattern():
    with pytest.raises(ValidationError):
        RequestCreate.model_validate({**VALID, "subject_ref": "ab"})
    with pytest.raises(ValidationError):
        RequestCreate.model_validate({**VALID, "subject_ref": "x; DROP TABLE users"})


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        RequestCreate.model_validate({**VALID, "route": "execute"})


def test_unknown_simulation_is_rejected():
    with pytest.raises(ValidationError):
        RequestCreate.model_validate({**VALID, "simulation": "skip_approval"})


def test_reason_length_bounds():
    with pytest.raises(ValidationError):
        RequestCreate.model_validate({**VALID, "reason": "abcd"})
    RequestCreate.model_validate({**VALID, "reason": "abcde"})


def test_proposal_cannot_carry_tenant_or_caller_identity():
    base = {
        "action_type": "issue_refund",
        "subject_ref": "acct-1042",
        "amount_cents": 1200,
        "currency": "USD",
        "rationale": "ok",
    }
    ProposedAction.model_validate(base)
    with pytest.raises(ValidationError):
        ProposedAction.model_validate({**base, "tenant_id": "other-tenant"})
    with pytest.raises(ValidationError):
        ProposedAction.model_validate({**base, "caller_id": "approver-1"})


def test_decision_reason_is_required():
    with pytest.raises(ValidationError):
        DecisionBody.model_validate({})
    assert DecisionBody.model_validate({"reason": "Confirmed duplicate"}).reason


def test_status_vocabulary_is_closed():
    assert {s.value for s in WorkflowStatus} == {
        "running",
        "pending_approval",
        "completed",
        "denied",
        "cancelled",
        "expired",
        "compensated",
        "failed",
        "timed_out",
        "unknown_outcome",
    }
