"""Graph state. Only JSON-serialisable primitives, because LangGraph checkpoints it to PostgreSQL."""

from typing import TypedDict


class WorkflowState(TypedDict, total=False):
    request_id: str
    tenant_id: str
    caller_id: str
    action_type: str
    subject_ref: str
    amount_cents: int
    currency: str
    reason: str
    simulation: str
    purpose: str
    deadline_seconds: float
    flags: list[str]
    model_calls: int
    proposal: dict
    route: str
    policy_codes: list[str]
    decision: str
    approver_id: str
    decision_reason: str
    ledger_entry_id: str
    posted: bool
    verified: bool
    final_status: str
    error_code: str
