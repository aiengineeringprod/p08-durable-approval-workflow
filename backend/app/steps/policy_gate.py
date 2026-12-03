"""Step 3 - policy gate. Runs every deterministic policy and aggregates them: deny > approval > execute.

Enforcement happens here, outside the model. A route of "approval" moves the request to
pending_approval before the graph pauses, so the durable record already says it is waiting.
"""

from datetime import UTC, datetime, timedelta

from ..policies import aggregate
from ..policies.limits import check_limits
from ..policies.scope import check_scope
from ..policies.untrusted_input import check_untrusted
from ..telemetry import policy_verdicts
from ..workflow.deps import Deps
from ..workflow.state import WorkflowState


async def run(state: WorkflowState, deps: Deps) -> dict:
    tenant, request_id = state["tenant_id"], state["request_id"]
    verdicts = [
        check_scope(state["tenant_id"], state["tenant_id"], state["action_type"]),
        check_limits(state["amount_cents"]),
        check_untrusted(state["reason"], state["proposal"]["rationale"]),
    ]
    route = aggregate(verdicts)
    flags = next((v.detail.get("flags", []) for v in verdicts if v.policy == "untrusted_input"), [])
    await deps.store.update_fields(tenant, request_id, flags=flags)
    codes = [verdict.code for verdict in verdicts if verdict.code]
    for verdict in verdicts:
        if verdict.route != "execute":
            policy_verdicts.labels(
                policy=verdict.policy, route=verdict.route, code=verdict.code or "none"
            ).inc()

    detail = {
        "route": route,
        "codes": codes,
        "verdicts": [{"policy": v.policy, "route": v.route, "code": v.code} for v in verdicts],
    }
    await deps.store.record_event(
        tenant_id=tenant,
        request_id=request_id,
        step="policy_gate",
        action="policy.evaluated",
        actor="policy-engine",
        outcome=route,
        detail=detail,
    )

    if route == "deny":
        await deps.store.transition(
            tenant,
            request_id,
            "running",
            "denied",
            route="deny",
            error_code=codes[0] if codes else "POLICY_DENIED",
        )
        return {
            "route": "deny",
            "policy_codes": codes,
            "final_status": "denied",
            "error_code": codes[0] if codes else "POLICY_DENIED",
        }
    if route == "approval":
        expires = datetime.now(UTC) + timedelta(seconds=deps.settings.approval_ttl_seconds)
        await deps.store.transition(
            tenant, request_id, "running", "pending_approval", route="approval", expires_at=expires
        )
        return {"route": "approval", "policy_codes": codes}
    await deps.store.update_fields(tenant, request_id, route="execute")
    return {"route": "execute", "policy_codes": codes}
