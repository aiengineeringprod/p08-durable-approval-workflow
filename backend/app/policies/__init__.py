"""Deterministic policy layer. Every proposed action passes these gates before any side effect.

Policies never call a model. Each returns a Verdict; the policy gate step aggregates them with
the precedence deny > approval > execute. Changing a threshold means bumping POLICY_VERSION.
"""

from dataclasses import dataclass, field

POLICY_VERSION = "p08-policy-2026.12-v1"
_RANK = {"execute": 0, "approval": 1, "deny": 2}


@dataclass(frozen=True)
class Verdict:
    policy: str
    route: str
    code: str | None = None
    detail: dict = field(default_factory=dict)


def aggregate(verdicts: list[Verdict]) -> str:
    """Most restrictive route wins. An empty list is a denial (deny by default)."""
    if not verdicts:
        return "deny"
    return max((verdict.route for verdict in verdicts), key=_RANK.__getitem__)
