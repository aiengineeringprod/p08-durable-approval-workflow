"""Regression replay: runs the versioned scenario dataset through the live API.

eval/scenarios.v1.json is the contract. Adding a scenario is a dataset change, not a code change.
"""

import json
import os
from pathlib import Path

import pytest

from tests.helpers import APPROVER_KEY, AUDITOR_KEY, REQUESTER_KEY, auth, request_body, running_app

DEFAULT_DATASET = Path(__file__).resolve().parents[3] / "eval" / "scenarios.v1.json"
DATASET = Path(os.environ.get("P08_SCENARIOS", DEFAULT_DATASET))
SCENARIOS = json.loads(DATASET.read_text(encoding="utf-8"))["scenarios"]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
async def test_scenario_produces_the_recorded_outcome(scenario):
    async with running_app() as (http, _app, tenant):
        created = await http.post(
            "/api/v1/requests",
            headers=auth(REQUESTER_KEY),
            json=request_body(tenant, **scenario["request"]),
        )
        assert created.status_code in (200, 202), created.text
        view = created.json()
        decision = scenario.get("decision")
        if decision:
            response = await http.post(
                f"/api/v1/requests/{view['id']}/{decision['action']}",
                headers=auth(APPROVER_KEY),
                json={"reason": "Replay."},
            )
            assert response.status_code == 200, response.text
            view = response.json()

        expect = scenario["expect"]
        assert view["status"] == expect["status"]
        assert view.get("error_code") == expect.get("error_code")
        if "route" in expect:
            assert view["route"] == expect["route"]
        rows = (await http.get("/api/v1/ledger/entries", headers=auth(AUDITOR_KEY))).json()
        kinds = sorted(row["kind"] for row in rows if row["request_id"] == view["id"])
        assert kinds == sorted(expect["ledger_kinds"])
