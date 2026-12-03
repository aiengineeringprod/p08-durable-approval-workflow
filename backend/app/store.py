"""Durable business state: requests, status transitions, decisions and the audit event log.

Every status change is a conditional UPDATE (compare-and-set on the current status), so two
concurrent approvals cannot both win, and every change passes the state machine first.
"""

import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .contracts import DomainError, WorkflowStatus
from .policies import POLICY_VERSION
from .workflow.state_machine import assert_transition

# Only these columns can be written through transition(). Status itself is always validated.
MUTABLE_FIELDS = frozenset(
    {
        "route",
        "decision",
        "decision_reason",
        "approver_id",
        "error_code",
        "ledger_entry_id",
        "compensated",
        "flags",
        "expires_at",
        "decided_at",
    }
)
REQUEST_COLUMNS = """
  id::text AS id, tenant_id, caller_id, purpose, action_type, subject_ref, amount_cents,
  currency, reason, status, route, decision, decision_reason, approver_id, error_code,
  ledger_entry_id::text AS ledger_entry_id, compensated, flags, simulation, deadline_seconds,
  fingerprint, expires_at, decided_at, trace_id, request_id, created_at, updated_at
"""


class StateConflict(DomainError):
    def __init__(self, message: str = "The request changed state; reload and retry"):
        super().__init__(409, "STATE_CONFLICT", message)


def _now() -> datetime:
    return datetime.now(UTC)


class WorkflowStore:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def create(self, row: dict) -> tuple[dict, bool]:
        """Insert a request. Returns (row, created). A repeated idempotency key returns the original."""
        async with self.engine.begin() as connection:
            inserted = await connection.execute(
                text(
                    "INSERT INTO workflow_requests_v1 (id, tenant_id, caller_id, purpose, "
                    "action_type, subject_ref, amount_cents, currency, reason, status, simulation, "
                    "deadline_seconds, idempotency_key, fingerprint, trace_id, request_id, "
                    "created_at, updated_at) VALUES (CAST(:id AS uuid), :tenant_id, :caller_id, "
                    ":purpose, :action_type, :subject_ref, :amount_cents, :currency, :reason, "
                    "'running', :simulation, :deadline_seconds, :idempotency_key, :fingerprint, "
                    ":trace_id, :request_id, :now, :now) "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING "
                    f"RETURNING {REQUEST_COLUMNS}"
                ),
                {**row, "now": _now()},
            )
            created = inserted.mappings().first()
        if created is not None:
            return dict(created), True
        existing = await self.find_by_key(row["tenant_id"], row["idempotency_key"])
        if existing is None:
            raise StateConflict("Idempotency key is being recorded; retry shortly")
        return existing, False

    async def find_by_key(self, tenant_id: str, key: str) -> dict | None:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    f"SELECT {REQUEST_COLUMNS} FROM workflow_requests_v1 "
                    "WHERE tenant_id = :tenant AND idempotency_key = :key"
                ),
                {"tenant": tenant_id, "key": key},
            )
            row = result.mappings().first()
        return dict(row) if row else None

    async def get(self, tenant_id: str, request_id: str) -> dict | None:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    f"SELECT {REQUEST_COLUMNS} FROM workflow_requests_v1 "
                    "WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant"
                ),
                {"id": request_id, "tenant": tenant_id},
            )
            row = result.mappings().first()
        return dict(row) if row else None

    async def list_recent(self, tenant_id: str, status: str | None = None) -> list[dict]:
        clause = "AND status = :status" if status else ""
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    f"SELECT {REQUEST_COLUMNS} FROM workflow_requests_v1 "
                    f"WHERE tenant_id = :tenant {clause} ORDER BY created_at DESC LIMIT 50"
                ),
                {"tenant": tenant_id, "status": status},
            )
            return [dict(row) for row in result.mappings().all()]

    async def list_all_by_status(self, status: str) -> list[dict]:
        """Cross-tenant scan used only at startup recovery. Never exposed through the API."""
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(f"SELECT {REQUEST_COLUMNS} FROM workflow_requests_v1 WHERE status = :status"),
                {"status": status},
            )
            return [dict(row) for row in result.mappings().all()]

    async def events(self, tenant_id: str, request_id: str) -> list[dict]:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    "SELECT id, step, action, actor, outcome, policy_version, detail, created_at "
                    "FROM workflow_events_v1 WHERE request_id = CAST(:id AS uuid) "
                    "AND tenant_id = :tenant ORDER BY id"
                ),
                {"id": request_id, "tenant": tenant_id},
            )
            return [dict(row) for row in result.mappings().all()]

    async def record_event(
        self,
        *,
        tenant_id: str,
        request_id: str,
        step: str,
        action: str,
        actor: str,
        outcome: str,
        detail: dict | None = None,
    ) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO workflow_events_v1 (request_id, tenant_id, step, action, actor, "
                    "outcome, policy_version, detail, created_at) VALUES (CAST(:request AS uuid), "
                    ":tenant, :step, :action, :actor, :outcome, :policy, CAST(:detail AS jsonb), "
                    ":now)"
                ),
                {
                    "request": request_id,
                    "tenant": tenant_id,
                    "step": step,
                    "action": action,
                    "actor": actor,
                    "outcome": outcome,
                    "policy": POLICY_VERSION,
                    "detail": json.dumps(detail or {}, default=str),
                    "now": _now(),
                },
            )

    async def transition(
        self, tenant_id: str, request_id: str, current: str, target: str, **fields
    ) -> dict:
        """Compare-and-set status change. Raises InvalidTransition or StateConflict."""
        assert_transition(current, target)
        unknown = set(fields) - MUTABLE_FIELDS
        if unknown:
            raise ValueError(f"Not a mutable workflow column: {sorted(unknown)}")
        assignments = "".join(f", {name} = :{name}" for name in fields)
        params = {
            **fields,
            "id": request_id,
            "tenant": tenant_id,
            "target": target,
            "current": current,
            "now": _now(),
        }
        async with self.engine.begin() as connection:
            updated = await connection.execute(
                text(
                    f"UPDATE workflow_requests_v1 SET status = :target, updated_at = :now"
                    f"{assignments} WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant "
                    f"AND status = :current RETURNING {REQUEST_COLUMNS}"
                ),
                params,
            )
            row = updated.mappings().first()
        if row is None:
            raise StateConflict()
        return dict(row)

    async def claim_decision(
        self,
        tenant_id: str,
        request_id: str,
        *,
        target: str,
        decision: str,
        approver_id: str,
        reason: str,
        error_code: str | None = None,
    ) -> dict:
        """Atomically record a human decision on a pending request.

        approve moves pending -> running so the graph can resume and execute. deny, cancel and
        expire are terminal and recorded directly. A second caller finds the row no longer pending.
        """
        assert_transition(WorkflowStatus.PENDING_APPROVAL, target)
        async with self.engine.begin() as connection:
            updated = await connection.execute(
                text(
                    "UPDATE workflow_requests_v1 SET status = :target, decision = :decision, "
                    "error_code = :error_code, "
                    "approver_id = :approver, decision_reason = :reason, decided_at = :now, "
                    "updated_at = :now WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant "
                    "AND status = 'pending_approval' RETURNING " + REQUEST_COLUMNS
                ),
                {
                    "target": target,
                    "decision": decision,
                    "approver": approver_id,
                    "reason": reason,
                    "error_code": error_code,
                    "now": _now(),
                    "id": request_id,
                    "tenant": tenant_id,
                },
            )
            row = updated.mappings().first()
        if row is None:
            raise StateConflict("This request is no longer pending approval")
        return dict(row)

    async def set_status_if(
        self, tenant_id: str, request_id: str, expected: str, target: str, **fields
    ) -> dict | None:
        """Terminal-write helper used by the finalize step. Returns None when already moved on."""
        assert_transition(expected, target)
        assignments = "".join(f", {name} = :{name}" for name in fields if name in MUTABLE_FIELDS)
        async with self.engine.begin() as connection:
            updated = await connection.execute(
                text(
                    f"UPDATE workflow_requests_v1 SET status = :target, updated_at = :now"
                    f"{assignments} WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant "
                    f"AND status = :expected RETURNING {REQUEST_COLUMNS}"
                ),
                {
                    **fields,
                    "target": target,
                    "now": _now(),
                    "id": request_id,
                    "tenant": tenant_id,
                    "expected": expected,
                },
            )
            row = updated.mappings().first()
        return dict(row) if row else None

    async def update_fields(self, tenant_id: str, request_id: str, **fields) -> None:
        unknown = set(fields) - MUTABLE_FIELDS
        if unknown:
            raise ValueError(f"Not a mutable workflow column: {sorted(unknown)}")
        assignments = "".join(f", {name} = :{name}" for name in fields)
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    f"UPDATE workflow_requests_v1 SET updated_at = :now{assignments} "
                    "WHERE id = CAST(:id AS uuid) AND tenant_id = :tenant"
                ),
                {**fields, "now": _now(), "id": request_id, "tenant": tenant_id},
            )

    @staticmethod
    def new_id() -> str:
        return str(uuid4())
