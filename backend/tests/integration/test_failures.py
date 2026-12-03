"""Integration: timeouts, bounded retries, unknown remote outcomes and compensation.

Faults are injected through the fixture-only simulation field or by replacing a dependency call.
"""

import asyncio

from app.contracts import DomainError
from app.ledger.refund_ledger import LedgerTimeout, RefundLedger
from app.providers.fixture import FixturePlanner
from tests.helpers import REQUESTER_KEY, auth, request_body, running_app


async def run_one(http, tenant, **overrides):
    response = await http.post(
        "/api/v1/requests", headers=auth(REQUESTER_KEY), json=request_body(tenant, **overrides)
    )
    assert response.status_code in (200, 202), response.text
    return response.json()


async def attempts(http, request_id):
    events = (
        await http.get(f"/api/v1/requests/{request_id}/events", headers=auth(REQUESTER_KEY))
    ).json()
    return [event for event in events if event["action"] == "ledger.post.attempt"]


async def posts_for(http, request_id):
    rows = (await http.get("/api/v1/ledger/entries", headers=auth(REQUESTER_KEY))).json()
    return [row for row in rows if row["request_id"] == request_id]


async def test_transient_timeout_is_retried_with_the_same_key_and_posts_once():
    async with running_app() as (http, _app, tenant):
        body = await run_one(http, tenant, simulation="transient_timeout")
        assert body["status"] == "completed"
        assert len(await attempts(http, body["id"])) == 2
        posts = await posts_for(http, body["id"])
        assert [row["kind"] for row in posts] == ["post"]


async def test_unknown_outcome_is_reconciled_by_idempotency_key_not_retried_blindly():
    async with running_app() as (http, _app, tenant):
        body = await run_one(http, tenant, simulation="unknown_outcome")
        assert body["status"] == "completed"
        events = (
            await http.get(f"/api/v1/requests/{body['id']}/events", headers=auth(REQUESTER_KEY))
        ).json()
        actions = [event["action"] for event in events]
        assert "ledger.reconcile" in actions
        assert len(await attempts(http, body["id"])) == 1
        assert len(await posts_for(http, body["id"])) == 1


async def test_verification_mismatch_triggers_compensation_with_a_reversing_entry():
    async with running_app() as (http, _app, tenant):
        body = await run_one(http, tenant, simulation="verify_mismatch")
        assert body["status"] == "compensated"
        assert body["compensated"] is True
        assert body["error_code"] == "VERIFICATION_FAILED"
        kinds = sorted(row["kind"] for row in await posts_for(http, body["id"]))
        assert kinds == ["post", "reverse"]


async def test_bounded_retries_end_in_an_actionable_failure_without_a_posting(monkeypatch):
    async def always_timeout(self, **_kwargs):
        raise LedgerTimeout("ledger down")

    monkeypatch.setattr(RefundLedger, "post", always_timeout)
    async with running_app(ledger_max_retries=2) as (http, _app, tenant):
        body = await run_one(http, tenant)
        assert body["status"] == "failed"
        assert body["error_code"] == "LEDGER_UNAVAILABLE"
        assert len(await attempts(http, body["id"])) == 3  # first try plus two retries
        assert await posts_for(http, body["id"]) == []


async def test_deadline_before_any_side_effect_is_timed_out_not_guessed():
    class SlowPlanner(FixturePlanner):
        async def propose(self, **kwargs):
            await asyncio.sleep(2)
            return await super().propose(**kwargs)

    async with running_app(planner=SlowPlanner()) as (http, _app, tenant):
        body = await run_one(http, tenant, deadline_seconds=0.3)
        assert body["status"] == "timed_out"
        assert body["error_code"] == "DEADLINE_EXCEEDED"
        assert await posts_for(http, body["id"]) == []


async def test_deadline_during_the_ledger_call_is_unknown_outcome_not_success(monkeypatch):
    async def hang(self, **_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr(RefundLedger, "post", hang)
    async with running_app() as (http, _app, tenant):
        body = await run_one(http, tenant, deadline_seconds=1.0)
        assert body["status"] == "unknown_outcome"
        assert body["error_code"] == "UNKNOWN_REMOTE_OUTCOME"


async def test_planner_dependency_failure_is_reported_with_its_own_code():
    class DownPlanner(FixturePlanner):
        async def propose(self, **_kwargs):
            raise DomainError(504, "DEPENDENCY_TIMEOUT", "Model request timed out")

    async with running_app(planner=DownPlanner()) as (http, _app, tenant):
        body = await run_one(http, tenant)
        assert body["status"] == "failed"
        assert body["error_code"] == "DEPENDENCY_TIMEOUT"
