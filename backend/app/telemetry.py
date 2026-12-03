"""OpenTelemetry spans per workflow step and Prometheus counters for outcomes and denials."""

import os
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p08-durable-approval-workflow"
tracer = trace.get_tracer(SERVICE, "1.0.0")

workflow_outcomes = Counter("p08_workflow_outcomes", "Terminal workflow statuses", ["status"])
policy_verdicts = Counter(
    "p08_policy_verdicts", "Policy routes that were not execute", ["policy", "route", "code"]
)
step_seconds = Histogram(
    "p08_step_seconds",
    "Duration of each workflow step",
    ["step"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)
model_calls = Counter("p08_model_calls", "Planner invocations", ["provider"])


@contextmanager
def step_span(step: str, request_id: str):
    """Span plus latency sample for one workflow step. request_id is a correlation key only."""
    with tracer.start_as_current_span(f"workflow.{step}") as span:
        span.set_attribute("p08.step", step)
        span.set_attribute("p08.request_id", request_id)
        with step_seconds.labels(step=step).time():
            yield span


def configure_tracing() -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
        )
    return provider
