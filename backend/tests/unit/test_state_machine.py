"""Unit tests: the status state machine. Every transition is either listed or rejected."""

import pytest

from app.contracts import TERMINAL_STATUSES
from app.contracts import WorkflowStatus as S
from app.workflow.state_machine import InvalidTransition, assert_transition, is_terminal

LEGAL = [
    (S.RUNNING, S.PENDING_APPROVAL),
    (S.RUNNING, S.COMPLETED),
    (S.RUNNING, S.COMPENSATED),
    (S.RUNNING, S.DENIED),
    (S.RUNNING, S.TIMED_OUT),
    (S.RUNNING, S.UNKNOWN_OUTCOME),
    (S.PENDING_APPROVAL, S.RUNNING),
    (S.PENDING_APPROVAL, S.DENIED),
    (S.PENDING_APPROVAL, S.CANCELLED),
    (S.PENDING_APPROVAL, S.EXPIRED),
    (S.UNKNOWN_OUTCOME, S.RUNNING),
    (S.UNKNOWN_OUTCOME, S.COMPLETED),
    (S.UNKNOWN_OUTCOME, S.FAILED),
]

ILLEGAL = [
    (S.COMPLETED, S.RUNNING),
    (S.DENIED, S.RUNNING),
    (S.PENDING_APPROVAL, S.COMPLETED),  # must pass through running and execution
    (S.PENDING_APPROVAL, S.COMPENSATED),
    (S.RUNNING, S.EXPIRED),
    (S.RUNNING, S.CANCELLED),
    (S.TIMED_OUT, S.RUNNING),
    (S.COMPENSATED, S.COMPLETED),
    (S.UNKNOWN_OUTCOME, S.DENIED),
]


@pytest.mark.parametrize("current,target", LEGAL)
def test_listed_transitions_are_allowed(current, target):
    assert_transition(current, target)


@pytest.mark.parametrize("current,target", ILLEGAL)
def test_unlisted_transitions_are_rejected(current, target):
    with pytest.raises(InvalidTransition):
        assert_transition(current, target)


def test_terminal_statuses_have_no_exit():
    from app.workflow.state_machine import TRANSITIONS

    for status in TERMINAL_STATUSES:
        assert TRANSITIONS[status] == frozenset(), status


def test_string_inputs_are_accepted():
    assert_transition("pending_approval", "running")
    assert is_terminal("denied") and not is_terminal("running")
