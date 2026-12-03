# P08 — Durable approval workflow

**Book chapter:** 08  
**Theme:** Orchestration  
**Status:** Product/engineering specification; implementation and empirical benchmarks are not included in this package.

## 1. Problem statement
Build resumable state-machine execution with human approval and compensation. The solution must be useful as a standalone learning project and composable into the evolving enterprise Agentic AI Engineering reference platform.

## 2. Goals and measurable outcomes
- Deliver the smallest complete vertical slice that demonstrates the capability.
- Make model-mediated behavior observable, bounded and independently testable.
- Enforce authentication, tenant scope, authorization and data minimization where applicable.
- Provide reproducible local execution and a deployment-ready service boundary.
- Produce evidence for correctness, safety, latency, cost and recovery.

## 3. Non-goals
- No unrestricted autonomous execution or implicit privilege escalation.
- No claim of production certification from a tutorial implementation.
- No dependence on a single model vendor or agent framework unless explicitly justified.
- No benchmark claims without a documented dataset, environment and repeatable procedure.

## 4. Personas and primary use cases
- **Application engineer:** integrates the capability through a typed API/SDK.
- **Platform operator:** configures limits, versions, health checks and operational policies.
- **Security reviewer:** verifies identity, authorization, data boundaries and audit evidence.
- **Business owner:** defines the outcome, risk tier and acceptance conditions.

## 5. Functional requirements
1. Accept a validated request with tenant, caller, purpose and correlation metadata.
2. Execute the capability through explicit, versioned contracts.
3. Validate all model-generated or externally supplied proposals before use.
4. Enforce configurable deadlines, budgets, retry limits and cancellation.
5. Persist state required for idempotency, recovery and audit.
6. Return a structured result with status, evidence references and actionable error codes.
7. Expose health/readiness and operational metrics.
8. Support deterministic test fixtures and replayable scenarios.

## 6. Non-functional requirements
- **Security:** least privilege, deny by default, input validation, secretless credentials where practical, safe logging.
- **Reliability:** bounded retries, timeout semantics, idempotency or compensation for side effects.
- **Performance:** record p50/p95/p99 latency and throughput under a declared workload.
- **Scalability:** stateless request handling where possible; durable state externalized.
- **Maintainability:** typed contracts, modular adapters, versioned configuration and ADRs.
- **Auditability:** actor, action, resource, policy version, timestamps and outcome evidence.
- **Privacy:** minimize retained content; apply tenant isolation, retention and deletion rules.

## 7. Proposed architecture
1. API or event ingress authenticates the caller and establishes tenant scope.
2. Orchestrator owns state, budget, deadlines and lifecycle.
3. Model/provider adapter is isolated behind a stable interface when LLM inference is required.
4. Validation and policy enforcement gate all proposed actions.
5. Capability service performs the narrowly scoped operation.
6. Durable store records state and idempotency keys.
7. Telemetry pipeline emits traces, metrics and structured audit events.

## 8. API and data contracts
Define versioned request, response, status and error schemas. Every request should carry a request ID, tenant ID, caller identity, purpose, deadline and idempotency key where side effects are possible. Never accept tenant identity solely from untrusted model output. Errors must distinguish validation, authentication, authorization, conflict, dependency timeout, rate limit, unknown remote outcome and internal failure.

## 9. Security and privacy
Create a threat model covering spoofing, tampering, repudiation, information disclosure, denial of service and elevation of privilege. Treat retrieved content and tool metadata as untrusted. Authorize at the final enforcement point, restrict egress, redact sensitive telemetry and test cross-tenant access attempts. Document residual risks and human intervention paths.

## 10. Observability
Emit correlated traces for ingress, planning/model calls, policy checks, tool execution, verification and persistence. Capture latency, token usage, tool-call counts, retries, policy denials, task outcome and cost attribution. Avoid logging secrets, unnecessary personal data or private model reasoning.

## 11. Test and evaluation strategy
- Unit tests for schemas, state transitions and deterministic policy logic.
- Contract tests for API and service boundaries.
- Integration tests with mocked and controlled dependencies.
- Failure injection for timeouts, duplicate messages and partial completion.
- Adversarial tests for prompt injection, malformed data and privilege escalation.
- Regression evaluation on a versioned scenario dataset.
- Load tests with declared concurrency and workload distribution.

## 12. Acceptance criteria
- [ ] Setup and execution work from a clean checkout using documented commands.
- [ ] API contracts and configuration are versioned.
- [ ] At least 10 positive, negative and boundary test cases exist.
- [ ] Authorization and tenant isolation tests pass.
- [ ] Timeout, retry and unknown-outcome behavior is demonstrated.
- [ ] Traces and operational metrics are queryable.
- [ ] README includes architecture, local run, test, security and troubleshooting steps.
- [ ] Known limitations and deferred production controls are documented.

## 13. Deliverables
Source code, Dockerfile, configuration examples, OpenAPI/JSON Schema contracts, migrations if needed, unit/integration/adversarial tests, sample fixtures, architecture diagrams, runbook, ADR and evaluation report.

## 14. Suggested repository layout
```text
p08-durable-approval-workflow/
  README.md  docs/PRD.md  docs/ADR/
  api/       src/         tests/unit/
  tests/integration/      tests/adversarial/
  fixtures/  eval/        deploy/
  observability/          security/
```

## 15. Risks and mitigations
- **Model variability:** isolate provider adapters and use deterministic contract tests.
- **Untrusted instructions:** preserve provenance and enforce policy outside the model.
- **Duplicate execution:** idempotency keys, deduplication and reconciliation.
- **Dependency outage:** deadlines, circuit breakers, bounded retries and safe fallback.
- **Scope expansion:** keep the first release to one measurable vertical slice.
