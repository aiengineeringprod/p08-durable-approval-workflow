# ADR 0001: LangGraph interrupts with a PostgreSQL checkpointer, and a claim-first decision

**Status:** accepted for this learning build.

## Context

A refund above the auto limit must wait for a named human, possibly for hours, and must survive a
process restart. The approver must not be able to double-release it, and a crash must not lose a
decision.

## Decision

1. Model the run as a LangGraph `StateGraph`. The approval node calls `interrupt()`. The checkpoint
   is stored in PostgreSQL through `AsyncPostgresSaver`, keyed by `thread_id = request_id`.
2. Store the business status in our own table (`workflow_requests_v1`). The checkpoint is the
   execution state; the table is the record used by queries and audit. Both are in one database.
3. A decision is first **claimed** with one conditional update (`pending_approval` to the target),
   then the graph is resumed with that decision. Startup recovery resumes a claimed-but-unresumed
   approval from the stored decision.
4. Node re-execution after resume is handled by putting every write after `interrupt()`.

## Alternatives considered

- **Polling loop or background worker per request.** Holds resources for hours and is lost on
  restart. Rejected.
- **Queue-driven approvals with no checkpoint.** The queue becomes a second source of truth and
  needs its own replay logic. Rejected for this slice.
- **Resume first, then record the decision.** A crash between the two would resume without a
  durable decision. Rejected in favour of claim-first.
- **Redis-backed checkpointer.** Adds a second store and weaker durability guarantees for the
  audit record. Deferred.

## Consequences

- Good: pause and resume survive restarts; decisions are atomic; one database to back up.
- Cost: the checkpoint tables are managed by LangGraph's schema, and the checkpointer uses `psycopg`
  alongside `asyncpg` for the business tables.
- Risk: a graph change that renames a node strands paused checkpoints. Node names are part of the
  contract and must be migrated deliberately.
