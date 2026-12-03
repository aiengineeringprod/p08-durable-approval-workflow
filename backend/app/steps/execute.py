"""Step 5 - execute. The only side effect: posting one refund to the ledger.

Retries are bounded and reuse one idempotency key, so a retry cannot double-post. If the ledger
times out after a possible commit, the step does not blindly retry. It records unknown_outcome,
reconciles by looking up the key, and continues only when the entry is confirmed.
"""

import asyncio

from ..ledger.refund_ledger import LedgerTimeout
from ..telemetry import step_span
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


def _fault_for(simulation: str, attempt: int) -> str | None:
    """Fixture-only fault plan. The API rejects simulations unless MODEL_PROVIDER=fixture."""
    if simulation == "transient_timeout" and attempt == 1:
        return "timeout_before_commit"
    if simulation == "unknown_outcome" and attempt == 1:
        return "timeout_after_commit"
    return None


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    key = f"refund:{request_id}"
    simulation = state.get("simulation", "none")
    max_attempts = deps.settings.ledger_max_retries + 1

    with step_span("execute", request_id):
        entry = None
        for attempt in range(1, max_attempts + 1):
            await deps.store.record_event(
                tenant_id=tenant,
                request_id=request_id,
                step="execute",
                action="ledger.post.attempt",
                actor="refund-ledger",
                outcome="attempt",
                detail={"attempt": attempt, "idempotency_key": key},
            )
            try:
                entry = await deps.ledger.post(
                    tenant_id=tenant,
                    request_id=request_id,
                    idempotency_key=key,
                    amount_cents=state["amount_cents"],
                    currency=state["currency"],
                    subject_ref=state["subject_ref"],
                    inject=_fault_for(simulation, attempt),
                )
                break
            except LedgerTimeout:
                if simulation == "unknown_outcome" and attempt == 1:
                    entry = await _reconcile(deps, state)
                    if entry is None:
                        return {
                            "final_status": "unknown_outcome",
                            "error_code": "UNKNOWN_REMOTE_OUTCOME",
                        }
                    break
                await deps.store.record_event(
                    tenant_id=tenant,
                    request_id=request_id,
                    step="execute",
                    action="ledger.post.timeout",
                    actor="refund-ledger",
                    outcome="retryable",
                    detail={"attempt": attempt},
                )
                if attempt < max_attempts:
                    await asyncio.sleep(0.02 * attempt)

        if entry is None:
            return {"final_status": "failed", "error_code": "LEDGER_UNAVAILABLE", "posted": False}

        await deps.store.update_fields(tenant, request_id, ledger_entry_id=entry["id"])
        await deps.store.record_event(
            tenant_id=tenant,
            request_id=request_id,
            step="execute",
            action="ledger.post.committed",
            actor="refund-ledger",
            outcome="committed",
            detail={"ledger_entry_id": entry["id"], "replayed": not entry.get("created", True)},
        )
        return {"ledger_entry_id": entry["id"], "posted": True}


async def _reconcile(deps: Deps, state: WorkflowState) -> dict | None:
    """Look up the idempotency key after an unknown outcome. None means it is still unknown."""
    tenant, request_id = state["tenant_id"], state["request_id"]
    await deps.store.transition(tenant, request_id, "running", "unknown_outcome")
    try:
        found = await deps.ledger.find(tenant_id=tenant, idempotency_key=f"refund:{request_id}")
    except LedgerTimeout:
        found = None
    if found is None:
        await deps.store.record_event(
            tenant_id=tenant,
            request_id=request_id,
            step="execute",
            action="ledger.reconcile",
            actor="refund-ledger",
            outcome="unknown",
            detail={},
        )
        return None
    await deps.store.transition(tenant, request_id, "unknown_outcome", "running")
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="execute",
        action="ledger.reconcile",
        actor="refund-ledger",
        outcome="found",
        detail={"ledger_entry_id": found["id"]},
    )
    return found
