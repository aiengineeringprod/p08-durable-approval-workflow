# Architecture

## Components

```text
browser ──> ui (nginx :8080 -> host 127.0.0.1:5208)
             │  /api, /health, /openapi.json, /docs, /metrics
             ▼
           api (FastAPI, uvicorn :8000, internal only)
             ├─ auth: X-API-Key -> tenant, caller, role (AUTH_KEYS)
             ├─ WorkflowService: create, decide, cancel, queries
             ├─ WorkflowRunner: deadlines, resume, startup recovery
             ├─ LangGraph StateGraph (one module per step)
             │    intake -> propose -> policy_gate -> [approval interrupt] -> execute -> verify -> finalize
             │                                        └──────────────────────────────┘ verify mismatch -> compensate
             ├─ planner adapter: fixture (default) | azure chat (opt-in, not verified live)
             └─ refund ledger: unique idempotency keys, reversing entries
           db (PostgreSQL 16)
             ├─ workflow_requests_v1   status, route, decision, flags, deadlines (compare-and-set)
             ├─ workflow_events_v1     append-only audit trail with policy_version
             ├─ ledger_entries_v1      postings and reversals
             └─ LangGraph checkpoint tables (created by AsyncPostgresSaver.setup)
           tracing (Jaeger, optional OTLP)
```

## Graph

| Node | File | Purpose | Writes |
|---|---|---|---|
| intake | `steps/intake.py` | Record acceptance | event |
| propose | `steps/propose.py` | Ask the planner; validate output; enforce budget | event, flags |
| policy_gate | `steps/policy_gate.py` | Scope, limits, untrusted-content verdicts; aggregate | flags, route, status |
| approval | `steps/approval.py` | `interrupt()`; record decision; segregation re-check | event |
| execute | `steps/execute.py` | One idempotent ledger write, bounded retries, reconciliation | ledger row, event |
| verify | `steps/verify.py` | Read back by key and compare | event |
| compensate | `steps/compensate.py` | Reversing entry on mismatch | ledger row, event |
| finalize | `steps/finalize.py` | Terminal status, compare-and-set | status, event |

Policy lives in `policies/` (one file per policy). The state machine is `workflow/state_machine.py`.

## Request lifecycle

1. `POST /api/v1/requests` authenticates, checks role and identity, and inserts the row. The
   `Idempotency-Key` is unique per tenant with a body fingerprint.
2. The graph runs until it either finishes or pauses at `approval` (status `pending_approval`,
   `expires_at` set). The checkpoint is written to PostgreSQL.
3. `POST .../approve|deny|cancel` claims the decision with one compare-and-set update. The
   claim is the only point that moves a pending request. Then the graph resumes from the checkpoint.
4. Startup recovery finds `running` rows. An approved row still paused at `approval` is resumed
   with its stored decision. Other running rows continue from their last checkpoint; the ledger key
   prevents double posting.

## Status model

`running`, `pending_approval`, `completed`, `denied`, `cancelled`, `expired`, `compensated`,
`failed`, `timed_out`, `unknown_outcome`. Allowed transitions are listed in
`workflow/state_machine.py`; every other transition is rejected with `STATE_CONFLICT`.

## Deadlines and unknown outcomes

- A deadline applies only to active work (`asyncio.timeout` around each run or resume).
- If the deadline fires before any ledger attempt: `timed_out` (`DEADLINE_EXCEEDED`).
- If it fires after an attempt: `unknown_outcome` (`UNKNOWN_REMOTE_OUTCOME`). Nothing is guessed.
- A lost response after commit is reconciled by looking up the idempotency key, not by re-posting.

## Data flow for sensitive content

- Stored: the reason (for approver context, max 300 characters), subject reference (pseudonymous),
  amount, decision reason, and event details. No model reasoning is stored.
- Logs: IDs, codes and outcomes. Validation errors never echo request values.
