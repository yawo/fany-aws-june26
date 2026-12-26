"""DD Milestone 2: additive diligence request/result plumbing."""

from __future__ import annotations

import json

from fany_agents import create_app
from fany_agents.harness.state import RunState, _run_state_from_payload
from fastapi.testclient import TestClient

from tests.agents.conftest import StubSpecialist, pl_graph

DEAL = "01J0DEAL000000000000000001"
DILIGENCE = {
    "workflow": "financial_dd",
    "workstreams": ["data_room", "financial_dd"],
    "context": {"currency": "EUR", "periods": ["FY2024"], "deal_multiple": 8.0},
}


def test_legacy_run_has_no_diligence_fields(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    client = TestClient(create_app(runner=runner))
    resp = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert "diligence" not in body  # legacy response shape preserved
    assert body["mode"] == "full"
    detail = client.get(f"/agents/runs/{body['run_id']}").json()
    assert "diligence_request" not in detail
    assert "diligence_result" not in detail


def test_diligence_run_snapshots_and_returns_result(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    client = TestClient(create_app(runner=runner))
    resp = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "full", "diligence": DILIGENCE},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["mode"] == "full"  # billing mode untouched by diligence
    assert body["diligence"]["workflow"] == "financial_dd"
    assert body["diligence"]["context_snapshot"]["deal_multiple"] == 8.0
    detail = client.get(f"/agents/runs/{body['run_id']}").json()
    assert detail["diligence_request"]["context"]["periods"] == ["FY2024"]
    assert detail["diligence_result"]["schema_version"] == "1.0"


def test_invalid_workstream_rejected_422(runner, registry) -> None:
    registry.register(StubSpecialist("expense"))
    client = TestClient(create_app(runner=runner))
    resp = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "diligence": {"workstreams": ["tax_dd"]}},
    )
    assert resp.status_code == 422


def test_screening_mode_unchanged_with_diligence(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    client = TestClient(create_app(runner=runner))
    resp = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "screening", "diligence": DILIGENCE},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["mode"] == "screening"
    assert resp.json()["deal_credit_fraction"] == 0.1


def test_run_state_payload_round_trip_and_legacy_rehydration() -> None:
    state = RunState(run_id="01J0RUN0000000000000000001", deal_id=DEAL)
    legacy = state.to_dict()
    assert "diligence_request" not in legacy
    restored = _run_state_from_payload(json.loads(json.dumps(legacy)))
    assert restored.diligence_request is None
    assert restored.diligence_result is None

    state.diligence_request = DILIGENCE
    state.diligence_result = {"schema_version": "1.0", "findings": []}
    payload = json.loads(json.dumps(state.to_dict()))
    restored = _run_state_from_payload(payload)
    assert restored.diligence_request == DILIGENCE
    assert restored.diligence_result == {"schema_version": "1.0", "findings": []}


def test_partial_diligence_failure_keeps_legacy_run_status(runner, registry, monkeypatch) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))

    def _boom(**kwargs: object) -> None:
        raise RuntimeError("diligence boom")

    monkeypatch.setattr("fany_agents.diligence.runner.execute_diligence", _boom)
    client = TestClient(create_app(runner=runner))
    resp = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "diligence": DILIGENCE},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "completed"  # legacy semantics unchanged
    assert body["adjusted_financials"] is not None
    assert body["diligence"]["stages"][0]["status"] == "failed"
