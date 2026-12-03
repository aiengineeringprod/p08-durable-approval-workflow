"""Step 6 - verify. Reads the posting back by idempotency key and compares it with the request.

A mismatch sends the run to compensation. An unreadable ledger is reported as an unknown remote
outcome rather than success, and is not compensated automatically, because the write may exist.
"""

from ..ledger.refund_ledger import LedgerTimeout
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    try:
        entry = await deps.ledger.find(tenant_id=tenant, idempotency_key=f"refund:{request_id}")
    except LedgerTimeout:
        return {
            "verified": False,
            "final_status": "unknown_outcome",
            "error_code": "UNKNOWN_REMOTE_OUTCOME",
        }

    observed_amount = entry["amount_cents"] if entry else None
    if state.get("simulation") == "verify_mismatch" and entry:
        observed_amount = entry["amount_cents"] + 1  # fixture-only: simulate a bad read-back
    matches = (
        entry is not None
        and observed_amount == state["amount_cents"]
        and entry["currency"] == state["currency"]
        and entry["subject_ref"] == state["subject_ref"]
    )
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="verify",
        action="posting.verified" if matches else "posting.mismatch",
        actor="verifier",
        outcome="verified" if matches else "mismatch",
        detail={"ledger_entry_id": entry["id"] if entry else None},
    )
    if matches:
        return {"verified": True}
    return {"verified": False, "error_code": "VERIFICATION_FAILED"}
