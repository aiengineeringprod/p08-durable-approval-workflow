"""Step 8 - finalize. Writes the terminal status once, using compare-and-set.

Steps that already wrote a terminal status (deny, cancel, expire) make this a no-op. Successful
runs move running -> completed here, after verification.
"""

from ..telemetry import workflow_outcomes
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    target = state.get("final_status")
    if target is None:
        target = "completed" if state.get("verified") else "failed"
    current = await deps.store.get(tenant, request_id)
    if current is None:
        return {}
    if current["status"] != target and current["status"] not in _TERMINAL:
        fields = {
            "ledger_entry_id": state.get("ledger_entry_id"),
            "error_code": state.get("error_code"),
        }
        fields = {k: v for k, v in fields.items() if v is not None}
        await deps.store.transition(tenant, request_id, current["status"], target, **fields)
    outcome = await deps.store.get(tenant, request_id)
    workflow_outcomes.labels(status=outcome["status"]).inc()
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="finalize",
        action="workflow.finished",
        actor="orchestrator",
        outcome=outcome["status"],
        detail={"error_code": outcome["error_code"]},
    )
    return {"final_status": outcome["status"]}


_TERMINAL = frozenset(
    {"completed", "denied", "cancelled", "expired", "compensated", "failed", "timed_out"}
)
