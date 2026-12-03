"""Shared test helpers: keys per role, an isolated test database, and an in-process ASGI client.

Integration tests need TEST_DATABASE_URL pointing at a database whose name starts with p08_test.
Each test uses its own tenant, so tests never see each other's rows.
"""

import os
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.contracts import Principal
from app.main import create_app
from app.providers.fixture import FixturePlanner

REQUESTER_KEY = "test-requester-" + "a" * 40
APPROVER_KEY = "test-approver-" + "b" * 40
AUDITOR_KEY = "test-auditor-" + "c" * 40
SAME_CALLER_APPROVER_KEY = "test-samecaller-" + "d" * 40
OTHER_REQUESTER_KEY = "test-other-req-" + "e" * 40
OTHER_APPROVER_KEY = "test-other-app-" + "f" * 40
REQUESTER_CALLER = "requester-1"
APPROVER_CALLER = "approver-1"


def keys_for(tenant: str) -> dict[str, Principal]:
    other = f"other-{tenant}"
    return {
        REQUESTER_KEY: Principal(tenant_id=tenant, caller_id=REQUESTER_CALLER, role="requester"),
        APPROVER_KEY: Principal(tenant_id=tenant, caller_id=APPROVER_CALLER, role="approver"),
        AUDITOR_KEY: Principal(tenant_id=tenant, caller_id="auditor-1", role="auditor"),
        SAME_CALLER_APPROVER_KEY: Principal(
            tenant_id=tenant, caller_id=REQUESTER_CALLER, role="approver"
        ),
        OTHER_REQUESTER_KEY: Principal(
            tenant_id=other, caller_id="other-requester", role="requester"
        ),
        OTHER_APPROVER_KEY: Principal(tenant_id=other, caller_id="other-approver", role="approver"),
    }


def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", "")
    if not url or not url.rsplit("/", 1)[-1].startswith("p08_test"):
        pytest.fail("Set TEST_DATABASE_URL to an isolated PostgreSQL database named p08_test*")
    return url


def new_tenant() -> str:
    return f"test-{uuid4().hex[:12]}"


def request_body(tenant: str, **overrides) -> dict:
    body = {
        "tenant_id": tenant,
        "caller_id": REQUESTER_CALLER,
        "purpose": "Refund a duplicate card charge",
        "action_type": "issue_refund",
        "subject_ref": "acct-1042",
        "amount_cents": 1200,
        "currency": "USD",
        "reason": "Customer was charged twice for invoice 778.",
        "deadline_seconds": 10,
        "simulation": "none",
    }
    body.update(overrides)
    return body


def auth(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


@asynccontextmanager
async def running_app(*, tenant: str | None = None, planner=None, **overrides):
    """Start the app (schema, checkpointer, recovery) and yield (client, app, tenant)."""
    tenant = tenant or new_tenant()
    settings = Settings(database_url=database_url(), auth_keys=keys_for(tenant), **overrides)
    app = create_app(settings, planner or FixturePlanner())
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http, app, tenant
