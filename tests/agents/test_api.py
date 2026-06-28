"""API contract: POST /agents/run + GET /agents/runs/{id} (AGENTS_05).

AGENTS_05 success criterion: "POST /agents/run?deal_id=<fixture> completes with
a final AdjustedFinancials." Also: every state transition produces an audit
event on the bus.
"""

from __future__ import annotations

from fany_agents import create_app
from fastapi.testclient import TestClient

from tests.agents.conftest import StubSpecialist, pl_graph


def test_post_agents_run_completes_with_adjusted_financials(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    app = create_app(runner=runner)
    client = TestClient(app)
    resp = client.post(
        "/agents/run?deal_id=01J0DEAL000000000000000001",
        json={"graph_slice": pl_graph()},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["deal_id"] == "01J0DEAL000000000000000001"
    assert body["status"] == "completed"
    assert body["adjusted_financials"] is not None
    assert body["adjusted_financials"]["adjustments"]
    run_id = body["run_id"]

    # GET /agents/runs/{id} returns the run state.
    detail = client.get(f"/agents/runs/{run_id}")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["run_id"] == run_id
    assert detail_body["status"] == "completed"
    assert detail_body["transitions"]  # state transitions recorded
    assert any(t["event"] == "run.started" for t in detail_body["transitions"])
    assert any(t["event"] == "run.finished" for t in detail_body["transitions"])


def test_get_unknown_run_returns_404(runner) -> None:
    app = create_app(runner=runner)
    client = TestClient(app)
    resp = client.get("/agents/runs/01J0NONEXISTENT000000000000")
    assert resp.status_code == 404


def test_every_state_transition_produces_audit_event(runner, registry, audit_bus) -> None:
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    runner.start_run("01J0DEAL000000000000000002", graph_slice=pl_graph())
    events = audit_bus.events
    event_types = [e["event"] for e in events]
    # Lifecycle: run.started -> agent.dispatched -> agent.completed ->
    # collect.completed -> confidence.aggregated -> finalise.completed -> run.finished
    assert "run.started" in event_types
    assert "agent.dispatched" in event_types
    assert "agent.completed" in event_types
    assert "confidence.aggregated" in event_types
    assert "finalise.completed" in event_types
    assert "run.finished" in event_types
    # Ordering: run.started precedes run.finished.
    assert event_types.index("run.started") < event_types.index("run.finished")


def test_health_endpoints(runner) -> None:
    app = create_app(runner=runner)
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
