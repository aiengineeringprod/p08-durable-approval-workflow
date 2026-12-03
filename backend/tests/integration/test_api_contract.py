"""Integration: API contract, authentication, identity binding, idempotency, errors and operations."""

from tests.helpers import (
    AUDITOR_KEY,
    REQUESTER_KEY,
    auth,
    request_body,
    running_app,
)


async def test_error_envelope_and_request_id_on_validation_failure():
    async with running_app() as (http, _app, tenant):
        response = await http.post(
            "/api/v1/requests",
            json=request_body(tenant, amount_cents=0),
            headers=auth(REQUESTER_KEY),
        )
        assert response.status_code == 422
        body = response.json()
        assert body["error"]["code"] == "VALIDATION_FAILED"
        assert body["request_id"]
        assert response.headers["X-Request-ID"]
        assert "amount_cents" in body["error"]["message"]


async def test_missing_or_wrong_key_is_rejected_with_401():
    async with running_app() as (http, _app, tenant):
        missing = await http.get("/api/v1/session")
        wrong = await http.get("/api/v1/session", headers=auth("not-a-configured-key-000000000000"))
        for response in (missing, wrong):
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


async def test_body_identity_must_match_the_credential():
    async with running_app() as (http, _app, tenant):
        response = await http.post(
            "/api/v1/requests",
            headers=auth(REQUESTER_KEY),
            json=request_body(tenant, caller_id="someone-else"),
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "IDENTITY_MISMATCH"


async def test_idempotency_key_replays_the_same_body_and_rejects_a_different_one():
    async with running_app() as (http, _app, tenant):
        first = await http.post(
            "/api/v1/requests",
            headers={**auth(REQUESTER_KEY), "Idempotency-Key": "refund-42"},
            json=request_body(tenant, amount_cents=1200),
        )
        again = await http.post(
            "/api/v1/requests",
            headers={**auth(REQUESTER_KEY), "Idempotency-Key": "refund-42"},
            json=request_body(tenant, amount_cents=1200),
        )
        assert first.status_code == 202 and again.status_code == 200
        assert first.json()["id"] == again.json()["id"]
        clash = await http.post(
            "/api/v1/requests",
            headers={**auth(REQUESTER_KEY), "Idempotency-Key": "refund-42"},
            json=request_body(tenant, amount_cents=1300),
        )
        assert clash.status_code == 409
        assert clash.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_invalid_idempotency_key_characters_are_rejected():
    async with running_app() as (http, _app, tenant):
        response = await http.post(
            "/api/v1/requests",
            headers={**auth(REQUESTER_KEY), "Idempotency-Key": "bad key!"},
            json=request_body(tenant),
        )
        assert response.status_code == 422


async def test_fault_simulation_is_refused_outside_fixture_mode():
    async with running_app(provider="azure") as (http, _app, tenant):
        response = await http.post(
            "/api/v1/requests",
            headers=auth(REQUESTER_KEY),
            json=request_body(tenant, simulation="unknown_outcome"),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "SIMULATION_NOT_ALLOWED"


async def test_session_policy_and_health_are_versioned_and_public_where_expected():
    async with running_app() as (http, _app, _tenant):
        session = (await http.get("/api/v1/session", headers=auth(REQUESTER_KEY))).json()
        assert session["role"] == "requester" and session["provider"] == "fixture"
        policy = (await http.get("/api/v1/policy", headers=auth(REQUESTER_KEY))).json()
        assert policy["policy_version"].startswith("p08-policy-")
        assert policy["auto_limit_cents"] < policy["approval_ceiling_cents"]
        assert (await http.get("/health/live")).json()["status"] == "alive"
        ready = await http.get("/health/ready")
        assert ready.status_code == 200 and ready.json()["status"] == "ready"


async def test_metrics_require_the_auditor_role_and_expose_workflow_series():
    async with running_app() as (http, _app, tenant):
        await http.post(
            "/api/v1/requests",
            headers=auth(REQUESTER_KEY),
            json=request_body(tenant, amount_cents=1200),
        )
        assert (await http.get("/metrics", headers=auth(REQUESTER_KEY))).status_code == 403
        metrics = await http.get("/metrics", headers=auth(AUDITOR_KEY))
        assert metrics.status_code == 200
        assert "p08_workflow_outcomes" in metrics.text


async def test_code_explained_reads_only_allowlisted_modules():
    async with running_app() as (http, _app, _tenant):
        ok = await http.get("/api/v1/code/graph", headers=auth(REQUESTER_KEY))
        assert ok.status_code == 200 and "StateGraph" in ok.json()["source"]
        denied = await http.get("/api/v1/code/config", headers=auth(REQUESTER_KEY))
        assert denied.status_code == 404
        assert denied.json()["error"]["code"] == "MODULE_NOT_ALLOWED"


async def test_openapi_documents_every_operation_with_summaries_and_tags():
    async with running_app() as (http, _app, _tenant):
        schema = (await http.get("/openapi.json")).json()
        operations = [
            (method, op) for path in schema["paths"].values() for method, op in path.items()
        ]
        assert len(operations) >= 15
        assert all(op.get("summary") and op.get("tags") for _method, op in operations)
        assert "/api/v1/requests/{request_id}/approve" in schema["paths"]
        assert (await http.get("/docs")).status_code == 200
