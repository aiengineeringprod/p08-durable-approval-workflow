"""Refund ledger: the single side-effecting capability of this workflow.

Every write carries an idempotency key, enforced by a unique constraint, so a retry or a
reconciliation can never post the same refund twice. Compensation is a separate reversing row.
"""

from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


class LedgerTimeout(Exception):
    """The ledger did not answer. The write may or may not have committed."""


class RefundLedger:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def post(
        self,
        *,
        tenant_id: str,
        request_id: str,
        idempotency_key: str,
        amount_cents: int,
        currency: str,
        subject_ref: str,
        inject: str | None = None,
    ) -> dict:
        """inject is fixture-only fault injection: timeout_before_commit | timeout_after_commit."""
        if inject == "timeout_before_commit":
            raise LedgerTimeout("ledger timed out before commit")
        row = await self._insert(
            tenant_id,
            request_id,
            "post",
            idempotency_key,
            amount_cents,
            currency,
            subject_ref,
            None,
        )
        if inject == "timeout_after_commit":
            raise LedgerTimeout("ledger response lost after commit")
        return row

    async def reverse(
        self, *, tenant_id: str, request_id: str, original: dict, idempotency_key: str
    ) -> dict:
        return await self._insert(
            tenant_id,
            request_id,
            "reverse",
            idempotency_key,
            original["amount_cents"],
            original["currency"],
            original["subject_ref"],
            original["id"],
        )

    async def find(self, *, tenant_id: str, idempotency_key: str) -> dict | None:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    "SELECT id::text AS id, kind, amount_cents, currency, subject_ref, "
                    "idempotency_key FROM ledger_entries_v1 "
                    "WHERE tenant_id = :tenant AND idempotency_key = :key"
                ),
                {"tenant": tenant_id, "key": idempotency_key},
            )
            row = result.mappings().first()
        return dict(row) if row else None

    async def list_entries(self, tenant_id: str, limit: int = 50) -> list[dict]:
        async with self.engine.connect() as connection:
            result = await connection.execute(
                text(
                    "SELECT id::text AS id, request_id::text AS request_id, kind, amount_cents, "
                    "currency, subject_ref, idempotency_key, "
                    "reverses_id::text AS reverses_id, created_at FROM ledger_entries_v1 "
                    "WHERE tenant_id = :tenant ORDER BY created_at DESC LIMIT :limit"
                ),
                {"tenant": tenant_id, "limit": limit},
            )
            return [dict(row) for row in result.mappings().all()]

    async def _insert(
        self,
        tenant_id,
        request_id,
        kind,
        idempotency_key,
        amount_cents,
        currency,
        subject_ref,
        reverses_id,
    ) -> dict:
        entry_id = str(uuid4())
        async with self.engine.begin() as connection:
            inserted = await connection.execute(
                text(
                    "INSERT INTO ledger_entries_v1 (id, tenant_id, request_id, kind, "
                    "idempotency_key, amount_cents, currency, subject_ref, reverses_id, created_at) "
                    "VALUES (CAST(:id AS uuid), :tenant, CAST(:request AS uuid), :kind, :key, "
                    ":amount, :currency, :subject, CAST(:reverses AS uuid), now()) "
                    "ON CONFLICT (tenant_id, idempotency_key) DO NOTHING "
                    "RETURNING id::text AS id"
                ),
                {
                    "id": entry_id,
                    "tenant": tenant_id,
                    "request": request_id,
                    "kind": kind,
                    "key": idempotency_key,
                    "amount": amount_cents,
                    "currency": currency,
                    "subject": subject_ref,
                    "reverses": str(reverses_id) if reverses_id else None,
                },
            )
            new_id = inserted.scalar()
        if new_id is None:
            existing = await self.find(tenant_id=tenant_id, idempotency_key=idempotency_key)
            return {**existing, "created": False}
        return {
            "id": new_id,
            "kind": kind,
            "amount_cents": amount_cents,
            "currency": currency,
            "subject_ref": subject_ref,
            "idempotency_key": idempotency_key,
            "created": True,
        }
