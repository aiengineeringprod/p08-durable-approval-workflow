"""Step 4 - human approval. A LangGraph interrupt: the graph pauses and its state is checkpointed.

interrupt() raises on first execution and returns the resume value on re-entry. Because the node
re-runs from its start after resume, nothing before interrupt() may write. The decision row was
already claimed atomically by the API (claim_decision); this node only records and routes.
"""

from langgraph.types import interrupt

from ..policies.segregation import check_segregation
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState

# Decision -> final status. approve continues to execute; everything else ends the run.
FINAL_FOR_DECISION = {"approve": None, "deny": "denied", "cancel": "cancelled", "expire": "expired"}


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    response = interrupt(
        {
            "request_id": request_id,
            "action_type": state["action_type"],
            "amount_cents": state["amount_cents"],
            "currency": state["currency"],
            "subject_ref": state["subject_ref"],
            "policy_codes": state.get("policy_codes", []),
            "awaiting": "approve | deny | cancel | expire",
        }
    )
    decision = response["decision"]
    approver = response.get("approver_id", "")
    if decision == "approve" and approver:
        try:
            check_segregation(state["caller_id"], approver)
        except Exception:
            decision = "deny"
            response = {**response, "reason": "Segregation of duties violated at resume"}

    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="approval",
        action="decision.recorded",
        actor=f"caller:{approver or 'system'}",
        outcome=decision,
        detail={"reason": response.get("reason", "")},
    )
    final = FINAL_FOR_DECISION[decision]
    update = {
        "decision": decision,
        "approver_id": approver,
        "decision_reason": response.get("reason", ""),
    }
    if final:
        update |= {"final_status": final, "error_code": f"REQUEST_{final.upper()}"}
    return update
