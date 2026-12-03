# Queries: traces, metrics and audit

## Prometheus (scrape `GET /metrics` with an auditor key)

```promql
# Terminal outcomes per status, last hour
sum by (status) (increase(p08_workflow_outcomes_total[1h]))

# Policy routes that were not "execute", by code (denials and approval queueing)
sum by (route, code) (increase(p08_policy_verdicts_total[1h]))

# p95 duration of the execute step
histogram_quantile(0.95, sum by (le) (rate(p08_step_seconds_bucket{step="execute"}[5m])))

# Planner invocations per provider
sum by (provider) (increase(p08_model_calls_total[1h]))
```

## Traces (Jaeger, when `OTEL_EXPORTER_OTLP_ENDPOINT` is set)

- Service: `p08-durable-approval-workflow`
- Span names: `workflow.intake`, `workflow.execute`, and so on. Attribute `p08.request_id` correlates
  a run with its audit trail.
- Suggested search: operation `workflow.execute`, tag `p08.request_id=<id>`.

## Audit trail (SQL, read-only role recommended)

```sql
-- Everything that happened to one request, in order
SELECT id, step, action, actor, outcome, policy_version, created_at
FROM workflow_events_v1
WHERE request_id = '<request-id>'
ORDER BY id;

-- Postings and reversals for one request
SELECT kind, amount_cents, currency, idempotency_key, reverses_id, created_at
FROM ledger_entries_v1
WHERE request_id = '<request-id>'
ORDER BY created_at;

-- Runs that need an operator (unknown remote outcome)
SELECT id, tenant_id, status, error_code, updated_at
FROM workflow_requests_v1
WHERE status = 'unknown_outcome'
ORDER BY updated_at;
```
