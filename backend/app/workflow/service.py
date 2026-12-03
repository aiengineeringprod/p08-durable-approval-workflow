"""Business operations behind the HTTP routes. Routes only parse, authenticate and serialise."""

import hashlib
import json
from datetime import UTC, datetime
from uuid import uuid4

from ..config import Settings
from ..contracts import DomainError, Principal, RequestCreate, RequestView, WorkflowStatus
from ..policies.segregation import check_segregation
from ..store import WorkflowStore
from .runner import WorkflowRunner
from .state import WorkflowState


def request_view(row: dict) -> RequestView:
    return RequestView(
        **{
            k: row[k]
            for k in RequestView.model_fields
            if k not in {"status", "flags", "compensated", "evidence_reference"}
        },
        status=WorkflowStatus(row["status"]),
        flags=list(row["flags"] or []),
        compensated=bool(row["compensated"]),
        evidence_reference=f"workflow_requests_v1/{row['id']}",
    )


def fingerprint(body: RequestCreate) -> str:
    canonical = body.model_dump(exclude={"simulation"})
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()


class WorkflowService:
    def __init__(self, *, store: WorkflowStore, runner: WorkflowRunner, settings: Settings):
        self.store = store
        self.runner = runner
        self.settings = settings

    async def create(
        self,
        principal: Principal,
        body: RequestCreate,
        idempotency_key: str | None,
        request_id: str | None,
    ) -> tuple[dict, bool]:
        """Returns (view, created). A repeated Idempotency-Key with the same body returns (view, False)."""
        if principal.role != "requester":
            raise DomainError(403, "ROLE_REQUIRED", "Creating requests requires the requester role")
        if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
            raise DomainError(
                403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential"
            )
        if body.simulation != "none" and self.settings.provider != "fixture":
            raise DomainError(
                422, "SIMULATION_NOT_ALLOWED", "Fault simulation is available only in fixture mode"
            )
        row, created = await self.store.create(
            {
                "id": WorkflowStore.new_id(),
                "tenant_id": principal.tenant_id,
                "caller_id": principal.caller_id,
                "purpose": body.purpose,
                "action_type": body.action_type,
                "subject_ref": body.subject_ref,
                "amount_cents": body.amount_cents,
                "currency": body.currency,
                "reason": body.reason,
                "simulation": body.simulation,
                "deadline_seconds": body.deadline_seconds,
                "idempotency_key": idempotency_key or str(uuid4()),
                "fingerprint": fingerprint(body),
                "trace_id": uuid4().hex,
                "request_id": request_id,
            }
        )
        if not created:
            if row["fingerprint"] != fingerprint(body):
                raise DomainError(
                    409,
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency-Key was used with a different request body",
                )
            return request_view(row).model_dump(), False
        initial: WorkflowState = {
            "request_id": row["id"],
            "tenant_id": row["tenant_id"],
            "caller_id": row["caller_id"],
            "action_type": row["action_type"],
            "subject_ref": row["subject_ref"],
            "amount_cents": row["amount_cents"],
            "currency": row["currency"],
            "reason": row["reason"],
            "purpose": row["purpose"],
            "simulation": row["simulation"],
            "deadline_seconds": row["deadline_seconds"],
        }
        await self.runner.start(
            tenant_id=row["tenant_id"],
            request_id=row["id"],
            initial=initial,
            deadline_seconds=row["deadline_seconds"],
        )
        return await self._reload(principal.tenant_id, row["id"]), True

    async def decide(
        self, principal: Principal, request_id: str, decision: str, reason: str
    ) -> dict:
        """approve / deny need the approver role; cancel is the requester's own action."""
        row = await self._load(principal.tenant_id, request_id)
        if decision == "cancel":
            if principal.role != "requester" or principal.caller_id != row["caller_id"]:
                raise DomainError(403, "ROLE_REQUIRED", "Only the requester can cancel")
        else:
            if principal.role != "approver":
                raise DomainError(403, "ROLE_REQUIRED", "Deciding requires the approver role")
            check_segregation(row["caller_id"], principal.caller_id)

        if row["status"] != WorkflowStatus.PENDING_APPROVAL:
            if row["decision"] == decision:  # replay of the same decision is a no-op
                return request_view(row).model_dump()
            raise DomainError(409, "ALREADY_DECIDED", f"Request is {row['status']}")

        expires_at = row["expires_at"]
        if expires_at and expires_at < datetime.now(UTC):
            await self.store.claim_decision(
                principal.tenant_id,
                request_id,
                target="expired",
                decision="expire",
                approver_id="system",
                reason="Approval window elapsed",
                error_code="REQUEST_EXPIRED",
            )
            await self.runner.resume(
                tenant_id=principal.tenant_id,
                request_id=request_id,
                value={
                    "decision": "expire",
                    "approver_id": "system",
                    "reason": "Approval window elapsed",
                },
            )
            raise DomainError(409, "APPROVAL_EXPIRED", "The approval window has elapsed")

        target, error_code = {
            "approve": ("running", None),
            "deny": ("denied", "REQUEST_DENIED"),
            "cancel": ("cancelled", "REQUEST_CANCELLED"),
        }[decision]
        await self.store.claim_decision(
            principal.tenant_id,
            request_id,
            target=target,
            decision=decision,
            approver_id=principal.caller_id,
            reason=reason,
            error_code=error_code,
        )
        await self.runner.resume(
            tenant_id=principal.tenant_id,
            request_id=request_id,
            value={"decision": decision, "approver_id": principal.caller_id, "reason": reason},
            deadline_seconds=row["deadline_seconds"],
        )
        return await self._reload(principal.tenant_id, request_id)

    async def get(self, tenant_id: str, request_id: str) -> dict:
        return await self._load(tenant_id, request_id)

    async def _load(self, tenant_id: str, request_id: str) -> dict:
        row = await self.store.get(tenant_id, request_id)
        if row is None:
            raise DomainError(404, "REQUEST_NOT_FOUND", "No workflow request with that ID")
        return row

    async def _reload(self, tenant_id: str, request_id: str) -> dict:
        return request_view(await self._load(tenant_id, request_id)).model_dump()
