# Threat model (STRIDE): durable approval workflow

Scope: the API, graph, store, ledger adapter and planner adapter in `backend/`. Assets: refund
postings, approval decisions, the audit trail, tenant data, API keys.

| Threat | Example | Control | Test |
|---|---|---|---|
| **Spoofing** | Caller sends another tenant's ID in the body | Tenant and caller come from the key; body must match (`IDENTITY_MISMATCH`) | `test_body_identity_must_match_the_credential` |
| **Spoofing** | Requester approves own request with an approver key | Segregation of duties on the server, checked in the service and re-checked at resume | `test_requester_cannot_approve_their_own_request...`, adversarial `test_an_approver_cannot_be_the_requester...` |
| **Tampering** | Model raises the amount or changes the account | Proposal must equal the requester's facts; extra fields rejected | `test_model_inflating_the_amount...`, unit `test_model_cannot_raise_the_amount` |
| **Tampering** | Model names another tenant | `ProposedAction` forbids extra fields; tenant never read from output | adversarial `test_model_naming_another_tenant...` |
| **Tampering** | Two approvers race to release one refund | Compare-and-set claim; second gets `ALREADY_DECIDED` | `test_decisions_are_idempotent_by_state...` |
| **Tampering** | Instruction injected in the reason forces execution | Untrusted-content policy forces approval; never auto-executes | adversarial `test_instruction_injected...`, `test_untrusted_instruction_in_reason...` |
| **Repudiation** | Denies having approved | Append-only event with actor, outcome, policy version; checkpoint records the interrupt payload | `test_mid_value_refund_pauses_at_a_durable_interrupt_until_approved` event assertions; `test_checkpoint_is_the_source_of_truth...` |
| **Information disclosure** | Another tenant reads a request | Tenant filter on every read; not-found instead of forbidden | `test_other_tenant_cannot_see_or_decide...` |
| **Information disclosure** | Validation error echoes personal data | Validation handler reports field names only | `test_error_envelope_and_request_id...` (asserts field names) |
| **Information disclosure** | Source or secrets read via Code Explained | Allowlisted module map; anything else is 404 | `test_code_explained_reads_only_allowlisted_modules` |
| **Denial of service** | Huge body or runaway model time | Body limits by field; model timeout; model call budget of 1 | `test_planner_dependency_failure...`; unit `test_model_call_budget_is_enforced` |
| **Denial of service** | Requests that never finish | Per-run deadline (max 30 s); timeouts classified, not hung | `test_deadline_before_any_side_effect...` |
| **Elevation of privilege** | Requester calls approve | Role gate in the service, independent of the UI | `test_roles_gate_creation_and_decisions` |
| **Elevation of privilege** | Fault injection in production to force outcomes | `simulation` rejected unless `MODEL_PROVIDER=fixture` | `test_fault_simulation_is_refused_outside_fixture_mode`, adversarial `test_fault_injection_cannot_be_switched_on...` |
| **Elevation of privilege** | Metrics exposed to requesters | `/metrics` requires the auditor role | `test_metrics_require_the_auditor_role...` |

## Trust boundaries

1. Browser to UI (untrusted): the key is kept in memory only.
2. UI or client to API: authenticated by `X-API-Key`; roles from `AUTH_KEYS`.
3. API to model: output is untrusted and validated before use.
4. API to ledger: the only side-effecting call; idempotency enforced by the database.

## Residual risks and human intervention

- **API keys are static bearer secrets.** Rotation is manual. Mitigation: keys of at least 32
  characters, local `.env` only, never committed. Deferred: short-lived tokens and an identity
  provider.
- **Untrusted-content detection is pattern-based.** It is a signal, not a guarantee. The primary
  controls are scope, limits and segregation. Human approval is the fallback for flagged content.
- **Reason text is retained** (up to 300 characters) for approver context. Deferred: retention
  schedule and deletion job.
- **`unknown_outcome` needs an operator** if the ledger cannot be read after a timeout. There is no
  automated reconciliation sweep in this build. The runbook is to query the ledger by
  `refund:<request_id>` and resolve the request manually.
- **Azure OpenAI is called with an API key** from a container secret, not managed identity. Deferred.
- **Egress** is not restricted by this application. Deferred to network policy.
- **Logs and traces** carry IDs and codes. Not verified in a running Jaeger here.
