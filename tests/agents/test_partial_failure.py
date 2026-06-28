"""Partial failure: one stub raises -> run status partial, confidence reduced (AGENTS_05).

AGENTS_05 success criterion: "A specialist failing returns the run as `partial`
with reduced confidence, not an error."

Also: the failed specialist's failure is emitted as an audit event, and the run
still produces a valid AdjustedFinancials (the surviving specialist's outputs
are preserved).
"""

from __future__ import annotations

from tests.agents.conftest import StubSpecialist, pl_graph


def test_one_specialist_failing_returns_partial_not_error(runner, registry, audit_bus) -> None:
    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=1))
    registry.register(StubSpecialist("revenue", confidence=0.6, raise_on_call=True))
    state = runner.start_run("01J0DEAL000000000000000001", graph_slice=pl_graph())
    assert state.status == "partial"
    assert "revenue" in state.failed_agents
    af = state.adjusted_financials
    assert af is not None
    assert af["status"] == "partial"
    # Surviving specialist's adjustment is preserved.
    assert any(a["agent_name"] == "expense" for a in af["adjustments"])
    # Confidence reduced: agent_conf = mean(0.8, 0.0) = 0.4 < 0.8.
    components = {c["component"]: c for c in af["components"]}
    assert components["agent"]["value"] == 0.4
    # Failure emitted on the audit bus.
    assert any(
        e.get("event") == "agent.failed" and e.get("specialist") == "revenue"
        for e in audit_bus.events
    )


def test_all_specialists_failing_still_returns_partial(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.8, raise_on_call=True))
    registry.register(StubSpecialist("revenue", confidence=0.6, raise_on_call=True))
    state = runner.start_run("01J0DEAL000000000000000002", graph_slice=pl_graph())
    assert state.status == "partial"
    assert set(state.failed_agents) == {"expense", "revenue"}
    af = state.adjusted_financials
    assert af is not None
    # agent_conf = mean(0, 0) = 0.0; rule_conf = 0.8; dq = 1.0
    # overall = 0.5*0.0 + 0.3*0.8 + 0.2*1.0 = 0.24 + 0.20 = 0.44
    assert af["confidence"] == 0.44
    assert af["adjustments"] == []
    assert af["flags"] == []


def test_failed_specialist_does_not_crash_http_api(runner, registry) -> None:
    from fany_agents import create_app
    from fastapi.testclient import TestClient

    registry.register(StubSpecialist("expense", confidence=0.8, raise_on_call=True))
    registry.register(StubSpecialist("revenue", confidence=0.6, raise_on_call=True))
    app = create_app(runner=runner)
    client = TestClient(app)
    resp = client.post(
        "/agents/run?deal_id=01J0DEAL000000000000000003",
        json={"graph_slice": pl_graph()},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "partial"
    assert body["adjusted_financials"] is not None
    assert body["adjusted_financials"]["confidence"] == 0.44
