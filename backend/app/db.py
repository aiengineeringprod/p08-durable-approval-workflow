"""Engine construction and business schema.

LangGraph checkpoint tables are created separately by AsyncPostgresSaver.setup().
Each statement runs on its own because asyncpg rejects multi-statement prepared SQL.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .contracts import TERMINAL_STATUSES, WorkflowStatus

STATUS_SQL = ", ".join(f"'{status.value}'" for status in WorkflowStatus)

SCHEMA_STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS workflow_requests_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      caller_id varchar(80) NOT NULL,
      purpose varchar(200) NOT NULL,
      action_type varchar(32) NOT NULL,
      subject_ref varchar(40) NOT NULL,
      amount_cents bigint NOT NULL CHECK (amount_cents > 0),
      currency char(3) NOT NULL,
      reason varchar(300) NOT NULL,
      status varchar(24) NOT NULL CHECK (status IN ({STATUS_SQL})),
      route varchar(16),
      decision varchar(16),
      decision_reason varchar(300),
      approver_id varchar(80),
      error_code varchar(64),
      ledger_entry_id uuid,
      compensated boolean NOT NULL DEFAULT false,
      flags text[] NOT NULL DEFAULT '{{}}',
      simulation varchar(32) NOT NULL DEFAULT 'none',
      deadline_seconds double precision NOT NULL,
      idempotency_key varchar(128) NOT NULL,
      fingerprint char(64) NOT NULL,
      expires_at timestamptz,
      decided_at timestamptz,
      trace_id char(32) NOT NULL,
      request_id varchar(64),
      created_at timestamptz NOT NULL,
      updated_at timestamptz NOT NULL,
      CONSTRAINT uq_request_idempotency UNIQUE (tenant_id, idempotency_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS workflow_requests_status_idx ON workflow_requests_v1 (status)",
    """
    CREATE TABLE IF NOT EXISTS workflow_events_v1 (
      id bigserial PRIMARY KEY,
      request_id uuid NOT NULL REFERENCES workflow_requests_v1(id) ON DELETE CASCADE,
      tenant_id varchar(80) NOT NULL,
      step varchar(32) NOT NULL,
      action varchar(64) NOT NULL,
      actor varchar(120) NOT NULL,
      outcome varchar(32) NOT NULL,
      policy_version varchar(32) NOT NULL,
      detail jsonb NOT NULL DEFAULT '{}'::jsonb,
      created_at timestamptz NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS workflow_events_request_idx ON workflow_events_v1 (request_id, id)",
    """
    CREATE TABLE IF NOT EXISTS ledger_entries_v1 (
      id uuid PRIMARY KEY,
      tenant_id varchar(80) NOT NULL,
      request_id uuid NOT NULL,
      kind varchar(16) NOT NULL CHECK (kind IN ('post', 'reverse')),
      idempotency_key varchar(160) NOT NULL,
      amount_cents bigint NOT NULL,
      currency char(3) NOT NULL,
      subject_ref varchar(40) NOT NULL,
      reverses_id uuid,
      created_at timestamptz NOT NULL,
      CONSTRAINT uq_ledger_idempotency UNIQUE (tenant_id, idempotency_key)
    )
    """,
)


def create_engine_for(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"timeout": 5, "command_timeout": 10},
    )


async def initialize_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        for statement in SCHEMA_STATEMENTS:
            await connection.execute(text(statement))


async def database_ready(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        return (await connection.scalar(text("SELECT 1"))) == 1


TERMINAL_SQL = ", ".join(f"'{status.value}'" for status in TERMINAL_STATUSES)
