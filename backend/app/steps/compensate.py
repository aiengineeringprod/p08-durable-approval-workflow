"""Step 7 - compensate. Reverses a posted refund with a separate, idempotent reversing entry.

Compensation never deletes the original row, so the audit trail keeps both the posting and its
reversal. Only a run that actually posted reaches this step.
"""

from ..ledger.refund_ledger import LedgerTimeout
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    original = await deps.ledger.find(tenant_id=tenant, idempotency_key=f"refund:{request_id}")
    if original is None:
        return {"final_status": "failed", "error_code": "COMPENSATION_NOT_NEEDED"}
    try:
        reversal = await deps.ledger.reverse(
            tenant_id=tenant,
            request_id=request_id,
            original=original,
            idempotency_key=f"reverse:{request_id}",
        )
    except LedgerTimeout:
        await deps.store.record_event(
            tenant_id=tenant,
            request_id=request_id,
            step="compensate",
            action="compensation.failed",
            actor="refund-ledger",
            outcome="failed",
            detail={"original_entry_id": original["id"]},
        )
        return {"final_status": "failed", "error_code": "COMPENSATION_FAILED"}

    await deps.store.update_fields(tenant, request_id, compensated=True)
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="compensate",
        action="compensation.applied",
        actor="refund-ledger",
        outcome="reversed",
        detail={"original_entry_id": original["id"], "reversal_entry_id": reversal["id"]},
    )
    return {"final_status": "compensated", "error_code": "VERIFICATION_FAILED"}
