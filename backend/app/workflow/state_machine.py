"""Domain status transitions. Pure logic: the store checks it before every status write.

Any transition not listed here is rejected with STATE_CONFLICT. Terminal states have no exits.
"""

from ..contracts import TERMINAL_STATUSES
from ..contracts import WorkflowStatus as S

TRANSITIONS: dict[S, frozenset[S]] = {
    S.RUNNING: frozenset(
        {
            S.PENDING_APPROVAL,
            S.COMPLETED,
            S.FAILED,
            S.COMPENSATED,
            S.TIMED_OUT,
            S.UNKNOWN_OUTCOME,
            S.DENIED,
        }
    ),
    S.PENDING_APPROVAL: frozenset({S.RUNNING, S.DENIED, S.CANCELLED, S.EXPIRED}),
    S.UNKNOWN_OUTCOME: frozenset({S.RUNNING, S.COMPLETED, S.COMPENSATED, S.FAILED}),
    S.COMPLETED: frozenset(),
    S.DENIED: frozenset(),
    S.CANCELLED: frozenset(),
    S.EXPIRED: frozenset(),
    S.COMPENSATED: frozenset(),
    S.FAILED: frozenset(),
    S.TIMED_OUT: frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: S, target: S):
        super().__init__(f"{current} -> {target} is not allowed")
        self.current, self.target = current, target


def can_transition(current: S | str, target: S | str) -> bool:
    return S(target) in TRANSITIONS[S(current)]


def assert_transition(current: S | str, target: S | str) -> None:
    if not can_transition(current, target):
        raise InvalidTransition(S(current), S(target))


def is_terminal(status: S | str) -> bool:
    return S(status) in TERMINAL_STATUSES
