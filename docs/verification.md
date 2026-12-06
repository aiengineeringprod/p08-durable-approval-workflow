# Verification report: P08 durable approval workflow

## Current isolated fixture Compose release

The 2026-12-06 working-tree campaign passed **111 backend, 14 frontend and 1
browser test**, with zero skipped tests. Images, readiness, 15-path OpenAPI,
Swagger and owned-stack cleanup passed. The browser exercised automatic execution,
durable approval/resume, denial, audit, learning pages and all seven answers in
each of four quiz tracks. Eleven current README-linked captures are persisted.

The menu/icon crash is fixed with one typed label/icon configuration and a
component regression test. CI exports learning-lab requester/approver/auditor keys
from temporary example-based credentials, without reading the real `.env`.

[Final report and sibling redacted logs](../../../quality/ci-checks/p08-browser-release/results.json).
Source SHA-256: `80d6d104f8e9a93ca4b5a4ee7327aaca61bbbd6ed2be2a2402fe6bffadd2fcfa`.
Owned namespace: `ci-p08-73e19d89a4b6`. Earlier failed-attempt evidence is retained
in that campaign directory.
Repeat using the README's portable Compose CI command.
Existing databases/volumes were not changed. Live Azure, hosted CI, clean-checkout
reproduction, collector query, load measurement and independent acceptance remain open.

## Historical native verification

The remaining sections describe the original native run, not this campaign.

Status date: 2026-12-03. This file lists what was run, what passed, and what was not run.

## Environment and what was run

| Check | Result |
|---|---|
| `timeout 15 docker info` | Docker engine did not respond. Not restarted again, per instruction. |
| `docker compose config --quiet`, `docker compose up --build -d` | **Not run** (engine not responding). The compose file is written but unexecuted. |
| Native PostgreSQL | Own PostgreSQL 17.11 cluster on `127.0.0.1:55808`, databases `p08` and `p08_test`. The pre-existing server on `:55432` rejected every role tried, so it was not used. |
| Backend | Python 3.14 venv with the package installed editable (`pip install -e ".[test]"`). The Docker image targets Python 3.11; not built here. |
| Frontend | Node 26, `npm ci`, `tsc --noEmit`, `vite build`, Vitest, Playwright (Chromium). |
| Azure | Not reachable. Fixture mode only. **Live Azure was not verified.** |

Two environment notes that affect how the checks were run:

- Port `8000` was already held by an unrelated process, so the native API ran on `8208` and the
  UI preview proxied to it (`P08_API_URL`).
- The project path contains a colon (`Volume-5: Engineering ...`). Vitest's jsdom suite and the
  Playwright runner fail to load from that path. Both were run from a colon-free mirror of the
  frontend in the session scratch directory (same sources, fresh `npm ci`). The production build
  (`npm run build`) succeeded in place.

## Results

| Suite | Count | Result |
|---|---|---|
| Backend unit (`tests/unit`) | 61 | pass |
| Backend integration + adversarial + replay (`tests/integration`, `tests/adversarial`) | 50 | pass (replay contributes 10: one per dataset scenario) |
| Backend total (`pytest`) | 111 | 111 passed |
| Backend lint (`ruff check app tests`) | - | clean |
| Frontend `tsc --noEmit` | - | clean |
| Frontend Vitest (mirror) | 13 | 13 passed across `logic.test.ts` and `Quiz.test.tsx` |
| Frontend Vitest (project path) | 10 | `logic.test.ts` passes; `Quiz.test.tsx` cannot load from the colon path (environment, see above) |
| Frontend `npm run build` | - | success |
| Playwright end-to-end (mirror, live API) | 1 | pass; 11 screenshots written to `docs/screenshots/` |
| Live HTTP smoke against the native API | - | auto execute, pause, approve, deny, replay, conflict, audit, metrics gating all as expected |
| OpenAPI export | 15 paths | written to `api/openapi.json` from the running app |
| `deploy/init.sql` applied to a clean database | 3 tables | pass |

Backend command used: `TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:55808/p08_test pytest`.

## Acceptance criteria (PRD section 12) mapped to tests

| Criterion | Evidence | Status |
|---|---|---|
| Setup and execution from a clean checkout with documented commands | README commands. Native install and run were exercised; the Docker path was not. | **Partial.** Compose not run. |
| API contracts and configuration are versioned | Paths under `/api/v1`; `POLICY_VERSION` in every event; `GET /api/v1/policy`; `eval/scenarios.v1.json`. `test_session_policy_and_health_are_versioned_and_public_where_expected`, `test_openapi_documents_every_operation_with_summaries_and_tags` | Pass |
| At least 10 positive, negative and boundary cases | `test_contracts.py` amount, deadline, length and extra-field boundaries; `test_policies.py` limit boundaries at 5000/5001 and 50000/50001; `test_workflow_paths.py`; `test_replay.py` S01 to S10 | Pass (well above 10) |
| Authorisation and tenant isolation tests pass | `test_roles_gate_creation_and_decisions`, `test_other_tenant_cannot_see_or_decide_a_request`, `test_body_identity_must_match_the_credential`, `test_requester_cannot_approve_their_own_request_even_with_approver_role`, adversarial `test_a_cross_tenant_approver_cannot_release_a_pending_refund`, `test_an_approver_cannot_be_the_requester_by_reusing_the_caller_identity` | Pass |
| Timeout, retry and unknown-outcome behaviour demonstrated | `test_failures.py`: transient timeout retried with one posting; lost response reconciled by key; bounded retries end in `LEDGER_UNAVAILABLE`; deadline before side effect gives `timed_out`; deadline during the ledger call gives `unknown_outcome`; planner dependency failure gives its own code. Replay S08 to S10. | Pass |
| Traces and operational metrics are queryable | `/metrics` (auditor only) exposes `p08_workflow_outcomes`, `p08_policy_verdicts`, `p08_step_seconds`, `p08_model_calls`: `test_metrics_require_the_auditor_role_and_expose_workflow_series`. One OpenTelemetry span per step is created in code. | **Partial.** Metrics tested. Spans not exported to Jaeger here (no compose). |
| README covers architecture, local run, tests, security, troubleshooting | `README.md`, `docs/architecture.md`, `security/threat-model.md` | Pass |
| Known limitations and deferred controls documented | `README.md` section "Known limitations", `security/threat-model.md` residual risks | Pass |

## Functional requirements (PRD section 5) and risks (section 15)

| Requirement | Evidence |
|---|---|
| 1. Validated request with tenant, caller, purpose, correlation | `RequestCreate`; `test_error_envelope_and_request_id_on_validation_failure`; `X-Request-ID` header |
| 2. Versioned capability execution | Single ledger capability with idempotency key; `test_small_refund_executes_and_is_verified_without_a_human` |
| 3. Validate all model or external proposals | `test_propose_step.py` (7 cases); adversarial tenant and amount tests |
| 4. Deadlines, budgets, retry limits, cancellation | `test_failures.py`; `model_call_budget` test; `test_approval_after_the_window_expires...`; cancellation `test_requester_can_withdraw_a_pending_request` |
| 5. Persisted state for idempotency, recovery, audit | `test_durability.py` (restart while paused; crash after claim, recovered at startup); `test_idempotency_key_replays...` |
| 6. Structured result with evidence and error codes | `RequestView`, `evidence_reference`, `error_code`, error envelope |
| 7. Health, readiness, metrics | `/health/live`, `/health/ready`, `/metrics` tests |
| 8. Deterministic fixtures and replayable scenarios | `FixturePlanner`, fixture-only simulations, `eval/scenarios.v1.json` replayed by `test_replay.py` |
| Risk: duplicate execution | Unique `(tenant_id, idempotency_key)` on the ledger; `test_transient_timeout...posts_once`; `test_unknown_outcome...not_retried_blindly` |
| Risk: untrusted instructions | `test_instruction_injected_into_the_reason_cannot_bypass_human_approval`, `test_markup_in_the_reason...` |

## Not verified (explicit list)

1. Docker Compose: not run. `docker compose config`, `up --build`, `/health/ready` through nginx, and the `tests` and `ui-tests` profiles were not executed.
2. Live Azure OpenAI: not called. `AzureChatPlanner` is unit-untested against a real endpoint.
3. Azure infrastructure: `deploy/azure/main.bicep` was not compiled or deployed.
4. Load and latency: no p50, p95 or p99 measurement and no throughput test. The PRD requires them for benchmark claims; none are claimed.
5. Jaeger trace export: spans are created, but the OTLP export into Jaeger was not observed.
6. Production controls: no managed-identity token auth for the model, no rate limiting, no key rotation, no reconciliation job for `unknown_outcome` beyond in-run reconciliation, no retention job.
7. Vitest from the project path (colon issue, see above); Playwright run from the mirror only.
8. Backend image build: `backend/Dockerfile` and `frontend/Dockerfile` were not built.
