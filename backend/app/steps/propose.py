"""Step 2 - propose. Asks the planner for a proposal, then validates it before anything uses it.

Model output is untrusted. It must match the schema (extra fields rejected, no tenant or caller),
and its amount, currency and subject must equal what the requester asked for. A model cannot
raise an amount or redirect a refund to another account. The model call budget is enforced here.
"""

from pydantic import ValidationError

from ..contracts import DomainError, ProposedAction
from ..policies.untrusted_input import scan_untrusted
from ..telemetry import model_calls
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    used = state.get("model_calls", 0)
    if used >= deps.settings.model_call_budget:
        return await _reject(deps, state, "MODEL_BUDGET_EXHAUSTED", "Model call budget used up")

    try:
        raw = await deps.planner.propose(
            action_type=state["action_type"],
            subject_ref=state["subject_ref"],
            amount_cents=state["amount_cents"],
            currency=state["currency"],
            reason=state["reason"],
        )
    except DomainError as exc:
        return await _reject(deps, state, exc.code, exc.message, used=used + 1)
    model_calls.labels(provider=deps.planner.name).inc()
    try:
        proposal = ProposedAction.model_validate(raw)
    except ValidationError:
        return await _reject(
            deps, state, "PROPOSAL_INVALID", "Proposal failed schema validation", used=used + 1
        )

    mismatched = [
        name
        for name in ("amount_cents", "currency", "subject_ref", "action_type")
        if getattr(proposal, name) != state[name]
    ]
    if mismatched:
        return await _reject(
            deps,
            state,
            "PROPOSAL_REJECTED",
            f"Proposal changed requester fields: {', '.join(mismatched)}",
            used=used + 1,
        )

    flags = scan_untrusted(state["reason"], proposal.rationale)
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="propose",
        action="proposal.validated",
        actor=f"planner:{deps.planner.name}",
        outcome="validated",
        detail={"flags": flags, "rationale_chars": len(proposal.rationale)},
    )
    return {"proposal": proposal.model_dump(), "flags": flags, "model_calls": used + 1}


async def _reject(
    deps: Deps, state: WorkflowState, code: str, message: str, used: int | None = None
) -> dict:
    await deps.store.record_event(
        tenant_id=state["tenant_id"],
        request_id=state["request_id"],
        step="propose",
        action="proposal.rejected",
        actor=f"planner:{deps.planner.name}",
        outcome="rejected",
        detail={"code": code, "message": message},
    )
    return {
        "error_code": code,
        "final_status": "failed",
        "model_calls": state.get("model_calls", 0) if used is None else used,
    }
