"""Integration: approvals survive a process restart. The graph resumes from PostgreSQL checkpoints."""

import asyncio

from app.contracts import WorkflowStatus
from tests.helpers import APPROVER_KEY, REQUESTER_KEY, auth, new_tenant, request_body, running_app


async def test_pending_approval_survives_a_restart_and_resumes_on_the_new_process():
    tenant = new_tenant()
    async with running_app(tenant=tenant) as (http, _app, _):
        created = (
            await http.post(
                "/api/v1/requests",
                headers=auth(REQUESTER_KEY),
                json=request_body(tenant, amount_cents=20_000),
            )
        ).json()
    # The first process has stopped. Nothing is held in memory for this request.
    async with running_app(tenant=tenant) as (http, _app, _):
        current = (
            await http.get(f"/api/v1/requests/{created['id']}", headers=auth(REQUESTER_KEY))
        ).json()
        assert current["status"] == "pending_approval"
        checkpoint = (
            await http.get(
                f"/api/v1/requests/{created['id']}/checkpoint", headers=auth(REQUESTER_KEY)
            )
        ).json()
        assert checkpoint["paused"] and checkpoint["next_nodes"] == ["approval"]
        approved = await http.post(
            f"/api/v1/requests/{created['id']}/approve",
            headers=auth(APPROVER_KEY),
            json={"reason": "Verified invoice."},
        )
        assert approved.json()["status"] == "completed"


async def test_decision_recorded_before_a_crash_is_completed_by_startup_recovery():
    tenant = new_tenant()
    async with running_app(tenant=tenant) as (http, app, _):
        created = (
            await http.post(
                "/api/v1/requests",
                headers=auth(REQUESTER_KEY),
                json=request_body(tenant, amount_cents=20_000),
            )
        ).json()
        # Simulate a crash between the atomic decision claim and the graph resume.
        await app.state.store.claim_decision(
            tenant,
            created["id"],
            target="running",
            decision="approve",
            approver_id="approver-1",
            reason="Verified invoice.",
        )
    # Restart: startup recovery must resume the paused graph with the stored decision.
    async with running_app(tenant=tenant) as (http, _app, _):
        for _ in range(50):
            current = (
                await http.get(f"/api/v1/requests/{created['id']}", headers=auth(REQUESTER_KEY))
            ).json()
            if current["status"] != "running":
                break
            await asyncio.sleep(0.05)
        assert current["status"] == WorkflowStatus.COMPLETED
        assert current["decision"] == "approve"
        ledger = (await http.get("/api/v1/ledger/entries", headers=auth(REQUESTER_KEY))).json()
        assert [row["request_id"] for row in ledger].count(created["id"]) == 1


async def test_checkpoint_is_the_source_of_truth_for_where_a_run_is_paused():
    async with running_app() as (http, _app, tenant):
        created = (
            await http.post(
                "/api/v1/requests",
                headers=auth(REQUESTER_KEY),
                json=request_body(tenant, amount_cents=20_000),
            )
        ).json()
        checkpoint = (
            await http.get(
                f"/api/v1/requests/{created['id']}/checkpoint", headers=auth(REQUESTER_KEY)
            )
        ).json()
        assert checkpoint["thread_id"] == created["id"]
        assert checkpoint["interrupt"]["awaiting"] == "approve | deny | cancel | expire"
