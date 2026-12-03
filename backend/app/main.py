"""FastAPI entry point: authentication, roles, routes, lifecycle and OpenAPI metadata.

Lifecycle: schema, LangGraph checkpoint tables and graph are created at startup; runs interrupted
by a restart are recovered from their checkpoints before the server accepts traffic.
"""

import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .contracts import (
    TERMINAL_STATUSES,
    CheckpointView,
    DecisionBody,
    DomainError,
    ErrorResponse,
    EventView,
    Principal,
    RequestCreate,
    RequestView,
)
from .db import create_engine_for, database_ready, initialize_schema
from .ledger.refund_ledger import RefundLedger
from .policies import POLICY_VERSION
from .policies.limits import APPROVAL_CEILING_CENTS, AUTO_LIMIT_CENTS
from .providers import build_planner
from .store import WorkflowStore
from .telemetry import configure_tracing
from .workflow.deps import Deps
from .workflow.graph import build_graph
from .workflow.runner import WorkflowRunner
from .workflow.service import WorkflowService, request_view

logger = logging.getLogger("p08")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
# Allowlist for the Code Explained page. Nothing outside this map is readable.
CODE_MODULES: dict[str, str] = {
    "graph": "workflow/graph.py",
    "runner": "workflow/runner.py",
    "service": "workflow/service.py",
    "state-machine": "workflow/state_machine.py",
    "intake": "steps/intake.py",
    "propose": "steps/propose.py",
    "policy-gate": "steps/policy_gate.py",
    "approval": "steps/approval.py",
    "execute": "steps/execute.py",
    "verify": "steps/verify.py",
    "compensate": "steps/compensate.py",
    "policies": "policies/__init__.py",
    "store": "store.py",
    "ledger": "ledger/refund_ledger.py",
    "api": "main.py",
}


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]
OptionalIdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$"),
]


def create_app(settings: Settings | None = None, planner=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg_pool import AsyncConnectionPool

        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        store = WorkflowStore(engine)
        ledger = RefundLedger(engine)
        active_planner = planner or build_planner(configured)
        pool = AsyncConnectionPool(
            conninfo=configured.database_url.replace("postgresql+asyncpg://", "postgresql://"),
            max_size=5,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0},
        )
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            await pool.open(wait=True, timeout=10)
            saver = AsyncPostgresSaver(pool)
            await saver.setup()
            deps = Deps(store=store, ledger=ledger, planner=active_planner, settings=configured)
            graph = build_graph(deps, saver)
            runner = WorkflowRunner(graph, store)
            app.state.settings = configured
            app.state.engine = engine
            app.state.store = store
            app.state.ledger = ledger
            app.state.graph = graph
            app.state.runner = runner
            app.state.planner = active_planner
            app.state.service = WorkflowService(store=store, runner=runner, settings=configured)
            decided = await store.list_all_by_status("running")
            recovered = await runner.recover(
                [row for row in decided if row["decision"] == "approve"],
                [row for row in decided if not row["decision"]],
            )
            if recovered:
                logger.info("recovered_runs count=%s", recovered)
            yield
        finally:
            await pool.close()
            await engine.dispose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P08 | Durable Approval Workflow",
        version="1.0.0",
        description=(
            "Refund proposals run as a LangGraph state machine. Deterministic policy decides "
            "whether an action executes, needs a named approver, or is denied. An approval is a "
            "checkpointed interrupt that survives restarts. Execution is one idempotent ledger "
            "write, verified by read-back and compensated by a reversing entry on mismatch. "
            "Every request requires X-API-Key; tenant and caller come from the credential. "
            "Requesters cannot approve their own requests."
        ),
        lifespan=lifespan,
        responses={
            code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 503)
        },
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error(
            "request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id
        )
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0"}

    @app.get(
        "/health/ready", tags=["Operations"], summary="Database, checkpointer and graph readiness"
    )
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await database_ready(request.app.state.engine):
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready", "policy_version": POLICY_VERSION}

    @app.get(
        "/api/v1/session", tags=["Session"], summary="Authenticated identity, role and runtime mode"
    )
    async def session(request: Request, principal: Identity) -> dict:
        return {
            **principal.model_dump(),
            "provider": request.app.state.settings.provider,
            "planner": request.app.state.planner.name,
            "policy_version": POLICY_VERSION,
        }

    @app.get(
        "/api/v1/policy",
        tags=["Session"],
        summary="Versioned policy thresholds in force for this deployment",
    )
    async def policy(principal: Identity) -> dict:
        return {
            "policy_version": POLICY_VERSION,
            "auto_limit_cents": AUTO_LIMIT_CENTS,
            "approval_ceiling_cents": APPROVAL_CEILING_CENTS,
            "allowed_actions": ["issue_refund"],
            "terminal_statuses": sorted(status.value for status in TERMINAL_STATUSES),
        }

    @app.get("/metrics", tags=["Operations"], summary="Auditor-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        if principal.role != "auditor":
            raise DomainError(403, "ROLE_REQUIRED", "Metrics require the auditor role")
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get(
        "/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained"
    )
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {
            "module": module,
            "path": f"backend/app/{relative}",
            "source": (APP_ROOT / relative).read_text(encoding="utf-8"),
        }

    @app.post(
        "/api/v1/requests",
        response_model=RequestView,
        status_code=202,
        tags=["Workflow"],
        summary="Start a refund workflow run",
        response_description="The run, paused at pending_approval or already finished. "
        "Returns 200 when the Idempotency-Key replays an identical body.",
        responses={200: {"model": RequestView}},
    )
    async def create_request(
        body: RequestCreate,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        view, created = await request.app.state.service.create(
            principal, body, idempotency_key, request.state.request_id
        )
        response.status_code = 202 if created else 200
        response.headers["Location"] = f"/api/v1/requests/{view['id']}"
        return view

    @app.get(
        "/api/v1/requests",
        response_model=list[RequestView],
        tags=["Workflow"],
        summary="Latest 50 requests in the caller's tenant",
    )
    async def list_requests(request: Request, principal: Identity, status: str | None = None):
        rows = await request.app.state.store.list_recent(principal.tenant_id, status)
        return [request_view(row) for row in rows]

    @app.get(
        "/api/v1/approvals",
        response_model=list[RequestView],
        tags=["Workflow"],
        summary="Pending approval queue for the caller's tenant",
    )
    async def approval_queue(request: Request, principal: Identity):
        rows = await request.app.state.store.list_recent(principal.tenant_id, "pending_approval")
        return [request_view(row) for row in rows]

    @app.get(
        "/api/v1/requests/{request_id}",
        response_model=RequestView,
        tags=["Workflow"],
        summary="Current status, decision and evidence references",
    )
    async def get_request(request_id: str, request: Request, principal: Identity):
        row = await request.app.state.service.get(principal.tenant_id, request_id)
        return request_view(row)

    @app.get(
        "/api/v1/requests/{request_id}/events",
        response_model=list[EventView],
        tags=["Audit"],
        summary="Append-only audit trail for one request",
    )
    async def request_events(request_id: str, request: Request, principal: Identity):
        await request.app.state.service.get(principal.tenant_id, request_id)
        rows = await request.app.state.store.events(principal.tenant_id, request_id)
        return [EventView(**row) for row in rows]

    @app.get(
        "/api/v1/requests/{request_id}/checkpoint",
        response_model=CheckpointView,
        tags=["Workflow"],
        summary="Durable LangGraph checkpoint: next node and pending interrupt payload",
    )
    async def request_checkpoint(request_id: str, request: Request, principal: Identity):
        await request.app.state.service.get(principal.tenant_id, request_id)
        return CheckpointView(**await request.app.state.runner.checkpoint(request_id))

    async def decide_request(
        request: Request, principal: Principal, request_id: str, decision: str, body: DecisionBody
    ) -> dict:
        return await request.app.state.service.decide(principal, request_id, decision, body.reason)

    @app.post(
        "/api/v1/requests/{request_id}/approve",
        response_model=RequestView,
        tags=["Workflow"],
        summary="Approve a pending request and resume execution",
    )
    async def approve(
        request_id: str,
        body: DecisionBody,
        request: Request,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        return await decide_request(request, principal, request_id, "approve", body)

    @app.post(
        "/api/v1/requests/{request_id}/deny",
        response_model=RequestView,
        tags=["Workflow"],
        summary="Deny a pending request; no side effect occurs",
    )
    async def deny(
        request_id: str,
        body: DecisionBody,
        request: Request,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        return await decide_request(request, principal, request_id, "deny", body)

    @app.post(
        "/api/v1/requests/{request_id}/cancel",
        response_model=RequestView,
        tags=["Workflow"],
        summary="Requester withdraws a pending request",
    )
    async def cancel(
        request_id: str,
        body: DecisionBody,
        request: Request,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        return await decide_request(request, principal, request_id, "cancel", body)

    @app.get(
        "/api/v1/ledger/entries",
        tags=["Audit"],
        summary="Refund ledger postings and reversals in the caller's tenant",
    )
    async def ledger_entries(request: Request, principal: Identity):
        return await request.app.state.ledger.list_entries(principal.tenant_id)

    return app


app = create_app()
