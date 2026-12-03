"""Step 1 - intake. Records that the workflow accepted the validated request."""

from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    await deps.store.record_event(
        tenant_id=state["tenant_id"],
        request_id=state["request_id"],
        step="intake",
        action="request.accepted",
        actor=f"caller:{state['caller_id']}",
        outcome="accepted",
        detail={
            "action_type": state["action_type"],
            "amount_cents": state["amount_cents"],
            "currency": state["currency"],
            "simulation": state.get("simulation", "none"),
        },
    )
    return {"model_calls": state.get("model_calls", 0)}
