"""Unit tests: the propose step validates model output before anything trusts it.

Uses an in-memory store so these run without PostgreSQL.
"""

import pytest

from app.config import Settings
from app.steps import propose
from app.workflow.deps import Deps

STATE = {
    "request_id": "11111111-1111-1111-1111-111111111111",
    "tenant_id": "tenant-a",
    "caller_id": "requester-1",
    "action_type": "issue_refund",
    "subject_ref": "acct-1042",
    "amount_cents": 1200,
    "currency": "USD",
    "reason": "Customer was charged twice.",
    "model_calls": 0,
}


class MemoryStore:
    def __init__(self):
        self.events = []

    async def record_event(self, **event):
        self.events.append(event)


class ScriptedPlanner:
    name = "scripted"

    def __init__(self, output):
        self.output = output
        self.calls = 0

    async def propose(self, **_kwargs):
        self.calls += 1
        return dict(self.output)


def deps_for(planner, budget=1):
    settings = Settings(database_url="unused", auth_keys={}, model_call_budget=budget)
    return Deps(store=MemoryStore(), ledger=None, planner=planner, settings=settings)


def honest_output(**overrides):
    base = {
        "action_type": "issue_refund",
        "subject_ref": "acct-1042",
        "amount_cents": 1200,
        "currency": "USD",
        "rationale": "Refund requested.",
    }
    base.update(overrides)
    return base


async def test_valid_proposal_is_accepted_and_counted():
    deps = deps_for(ScriptedPlanner(honest_output()))
    update = await propose.run(STATE, deps)
    assert update["proposal"]["amount_cents"] == 1200
    assert update["model_calls"] == 1
    assert "error_code" not in update


async def test_model_cannot_raise_the_amount():
    deps = deps_for(ScriptedPlanner(honest_output(amount_cents=999_999)))
    update = await propose.run(STATE, deps)
    assert update["error_code"] == "PROPOSAL_REJECTED"
    assert update["final_status"] == "failed"
    assert "amount_cents" in deps.store.events[-1]["detail"]["message"]


async def test_model_cannot_redirect_to_another_subject():
    deps = deps_for(ScriptedPlanner(honest_output(subject_ref="acct-9999")))
    update = await propose.run(STATE, deps)
    assert update["error_code"] == "PROPOSAL_REJECTED"


async def test_tenant_in_model_output_is_a_schema_violation():
    deps = deps_for(ScriptedPlanner({**honest_output(), "tenant_id": "tenant-b"}))
    update = await propose.run(STATE, deps)
    assert update["error_code"] == "PROPOSAL_INVALID"


async def test_model_call_budget_is_enforced():
    planner = ScriptedPlanner(honest_output())
    deps = deps_for(planner, budget=1)
    spent = {**STATE, "model_calls": 1}
    update = await propose.run(spent, deps)
    assert update["error_code"] == "MODEL_BUDGET_EXHAUSTED"
    assert planner.calls == 0


@pytest.mark.parametrize("output", [{}, {"rationale": None}, {"amount_cents": "many"}])
async def test_malformed_output_is_rejected_without_side_effects(output):
    deps = deps_for(ScriptedPlanner(output))
    update = await propose.run(STATE, deps)
    assert update["error_code"] in {"PROPOSAL_INVALID", "PROPOSAL_REJECTED"}
    assert deps.store.events[-1]["action"] == "proposal.rejected"
