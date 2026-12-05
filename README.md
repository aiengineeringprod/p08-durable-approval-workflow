# P08 | Durable Approval Workflow

## Run with Docker Compose (primary path)

```bash
cp .env.example .env
# Fill in P08_REQUESTER_KEY, P08_APPROVER_KEY, P08_AUDITOR_KEY and POSTGRES_PASSWORD.
# Generate each with: openssl rand -hex 32
docker compose up --build -d
curl -fsS http://127.0.0.1:5208/health/ready
open http://127.0.0.1:5208            # UI (port 5208 = 5200 + 08)
```

- API docs (Swagger): `http://127.0.0.1:5208/docs` (proxied through the UI).
- Traces (optional): `http://127.0.0.1:16698` (Jaeger).
- Tests in containers: `docker compose --profile test run --rm tests` (backend) and
  `docker compose --profile test run --rm ui-tests` (frontend).

> **Status of this run:** the Docker engine was unresponsive in the verification environment, so
> `docker compose` was **not** executed. The stack was verified natively instead (see below and
> [docs/verification.md](docs/verification.md)).

## About

Refund proposals run as a LangGraph state machine. Policy decides whether an action executes, waits
for a named approver, or is denied. The approval is a checkpointed interrupt in PostgreSQL, so it
survives a restart. The posting is idempotent, verified by read-back,
and compensated by a reversing entry on mismatch.

## Screenshots

| Workflow paused for approval | Auto-executed refund |
|---|---|
| ![Pending approval](docs/screenshots/workflow-pending.png) | ![Auto execution](docs/screenshots/workflow-auto.png) |
| **Approval queue** | **Completed after approval** |
| ![Approval queue](docs/screenshots/approval-queue.png) | ![Completed](docs/screenshots/workflow-completed.png) |
| **Audit trail** | **Denied** |
| ![Audit trail](docs/screenshots/audit-trail.png) | ![Denied](docs/screenshots/workflow-denied.png) |
| **Knowledge base** | **Code explained** |
| ![Knowledge base](docs/screenshots/knowledge-base.png) | ![Code explained](docs/screenshots/code-explained.png) |
| **API explorer** | **Check my understanding** |
| ![API explorer](docs/screenshots/api-explorer.png) | ![Understanding](docs/screenshots/understanding.png) |

Mobile layout: [docs/screenshots/mobile.png](docs/screenshots/mobile.png).

## What it demonstrates

| Capability | Where |
|---|---|
| Deterministic policy routes: execute (up to $50.00), approval (up to $500.00), deny (above) | `backend/app/policies/`, `steps/policy_gate.py` |
| Durable pause and resume across restarts | `workflow/graph.py`, `steps/approval.py`, `workflow/runner.py` |
| Atomic decisions, idempotent replays, explicit conflicts | `store.py` (`claim_decision`), `workflow/service.py` |
| Segregation of duties and role gating | `policies/segregation.py`, `workflow/service.py` |
| Untrusted model and requester content | `steps/propose.py`, `policies/untrusted_input.py` |
| Idempotent posting, bounded retries, unknown-outcome reconciliation | `ledger/refund_ledger.py`, `steps/execute.py` |
| Read-back verification and compensation | `steps/verify.py`, `steps/compensate.py` |
| Append-only audit trail with policy version | `workflow_events_v1`, `GET /api/v1/requests/{id}/events` |

## Architecture

Summary in [docs/architecture.md](docs/architecture.md). In short: `ui` (nginx) proxies `/api` to
`api` (FastAPI). `api` runs a LangGraph graph with one module per step, stores state in PostgreSQL
16, and calls a single side-effecting capability (the refund ledger).

```text
backend/app/
  main.py  config.py  contracts.py  db.py  store.py  telemetry.py  providers/  ledger/
  policies/   one file per policy: scope, limits, untrusted_input, segregation
  steps/      one file per step: intake, propose, policy_gate, approval, execute, verify, compensate, finalize
  workflow/   graph.py, runner.py (deadlines and recovery), service.py, state_machine.py, state.py, deps.py
```

## Roles and keys

| Role | Can | Key variable |
|---|---|---|
| requester | Start a request; withdraw own pending request | `P08_REQUESTER_KEY` (caller `requester-1`) |
| approver | Approve or deny pending requests, not own | `P08_APPROVER_KEY` (caller `approver-1`) |
| auditor | Read everything in the tenant; `/metrics` | `P08_AUDITOR_KEY` (caller `auditor-1`) |

Keys are generated into `.env`, which is gitignored. Only `.env.example` is committed.

## Run without Docker (local)

Requires Python 3.11+ and PostgreSQL 16 (or 17) on a local port.

```bash
# Database
createdb p08 && createdb p08_test

# Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
export DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:5432/p08
export AUTH_KEYS='{"<requester-key>":{"tenant_id":"learning-lab","caller_id":"requester-1","role":"requester"},"<approver-key>":{"tenant_id":"learning-lab","caller_id":"approver-1","role":"approver"},"<auditor-key>":{"tenant_id":"learning-lab","caller_id":"auditor-1","role":"auditor"}}'
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend (dev server proxies /api to port 8000; set P08_API_URL to change it)
cd ../frontend && npm ci && npm run dev -- --port 5208
```

## Tests

```bash
# Backend: unit, integration, adversarial and replay (needs a p08_test* database)
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:5432/p08_test pytest

# Frontend
cd frontend
npm run build          # runs tsc, then vite build
npm test               # Vitest: flow derivation, policy wording, quiz logic
npm run test:e2e       # Playwright against P08_BASE_URL (default http://127.0.0.1:5208)
```

The replay suite reads [eval/scenarios.v1.json](eval/scenarios.v1.json). Adding a scenario is a
dataset change.

Test counts and the full acceptance mapping are in [docs/verification.md](docs/verification.md).

## Security

- Tenant and caller come only from the API key. Request bodies must match, or the call is refused.
- Model output is untrusted: it is schema-checked, cannot carry identity, and cannot change the
  amount, currency or account.
- Instruction-like text in a reason or rationale forces human approval; it never auto-executes.
- Requesters cannot approve their own requests (enforced on the server).
- Fault simulation is refused unless `MODEL_PROVIDER=fixture`.
- `/metrics` requires the auditor role. Code Explained serves an allowlist of modules only.
- Threat model: [security/threat-model.md](security/threat-model.md).

## Troubleshooting

| Symptom | Check |
|---|---|
| `api` never becomes healthy in Compose | `docker compose logs api`. Usually `AUTH_KEYS` (keys must be 32+ characters and not start with `replace-`). |
| `401 AUTHENTICATION_REQUIRED` | The key does not match `AUTH_KEYS`. Keys are compared exactly. |
| `403 ROLE_REQUIRED` | Use the requester key to create and the approver key to decide. |
| `403 SEGREGATION_OF_DUTIES` | The approver's caller ID equals the requester's. Use a different approver. |
| `409 APPROVAL_EXPIRED` | The approval window (`APPROVAL_TTL_SECONDS` default 24 h) passed. Submit a new request. |
| Run stuck in `running` after a restart | Check logs for `recovery_failed`. Recovery resumes each run from its checkpoint. |
| Run in `unknown_outcome` | The ledger did not confirm the write. Query the ledger by `refund:<request_id>` (see `observability/queries.md`). Do not re-submit blindly. |
| `422 SIMULATION_NOT_ALLOWED` | Fault simulation works only with `MODEL_PROVIDER=fixture`. |
| UI shows "Connect with your API key" after refresh | Keys are held in memory only, by design. |

## Known limitations and deferred controls

- Docker Compose was not executed in this verification. Azure OpenAI was not called (fixture mode
  only). The Bicep template is a reviewed starting point, not a validated deployment.
- No managed-identity token auth for the model; no key rotation; static bearer API keys.
- Untrusted-content detection is pattern-based and is a signal, not a guarantee.
- No automated reconciliation sweep for `unknown_outcome`; resolution is manual.
- No latency, throughput or load measurements; no benchmark claims are made.
- Retention and deletion of reasons and events are not automated.
- Single replica: the checkpointer and runner are correct across restarts, but there is no
  leader election for concurrent recovery across multiple replicas.
- The Azure Container Apps UI-to-API ingress wiring is not validated.

## Layout

```text
backend/       FastAPI app, graph, policies, ledger, tests (unit, integration, adversarial)
frontend/      React + Vite UI, Vitest, Playwright e2e
deploy/        init.sql (business schema), azure/ (Bicep reference)
eval/          versioned replay dataset
fixtures/      sample request bodies
api/           openapi.json exported from the running app
docs/          architecture, verification, ADR, screenshots, PRD copy
security/      threat model
observability/ metrics, trace and audit queries
```

Specification: [docs/PRD.md](docs/PRD.md). Decision record: [docs/ADR/0001-langgraph-interrupts-and-postgres-checkpointer.md](docs/ADR/0001-langgraph-interrupts-and-postgres-checkpointer.md).

## Bind mounts replaced by build-time copies

Docker Desktop cannot bind-mount from a path containing a colon, so these mounts were replaced by copying the content into the image at build time. Runtime paths are unchanged.

- `tests` service: `./eval` is now baked into the test image at `/eval` (`backend/Dockerfile` test stage, via `additional_contexts`).

After editing these files, rebuild with `docker compose build <service>`.

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
Browser scenarios are not part of this project's baseline CI gate.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p08
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
