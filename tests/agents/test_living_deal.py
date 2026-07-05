"""test_living_deal: snapshot versions + diff + progress + preliminary flags (AGENTS_23)."""

from __future__ import annotations

from fany_agents import create_app
from fastapi.testclient import TestClient

from tests.agents.conftest import StubSpecialist, pl_graph

DEAL = "01J0DEAL000000000000000001"


def _client(runner, registry):
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1, flags=2))
    return TestClient(create_app(runner=runner))


def _run(client) -> str:
    r = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert r.status_code == 201, r.text
    return r.json()["run_id"]


def test_each_run_records_an_incrementing_version(runner, registry) -> None:
    client = _client(runner, registry)
    _run(client)
    _run(client)
    versions = client.get(f"/deals/{DEAL}/versions").json()["versions"]
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[1]["parent_version"] == 1
    assert versions[0]["document_set_hash"]  # a real hash of the doc set


def test_diff_between_versions(runner, registry) -> None:
    client = _client(runner, registry)
    _run(client)
    _run(client)
    d = client.get(f"/deals/{DEAL}/diff", params={"from_version": 1, "to_version": 2})
    assert d.status_code == 200
    body = d.json()
    assert body["from_version"] == 1 and body["to_version"] == 2
    assert "metric_deltas" in body


def test_progress_shows_stages_and_preliminary_flags(runner, registry) -> None:
    client = _client(runner, registry)
    run_id = _run(client)
    prog = client.get(f"/deals/{DEAL}/runs/{run_id}/progress").json()
    stages = {e["stage"] for e in prog["stages"]}
    assert {"ingested", "extracted", "linked", "outputs", "completed"} <= stages
    assert prog["complete"] is True
    # Flags are surfaced from the first specialist. On a COMPLETE run they are
    # the final flags, so they must NOT wear a scary "PRELIMINARY" badge.
    assert prog["preliminary_flags"]
    assert all(f["status"] == "FINAL" for f in prog["preliminary_flags"])


def test_progress_is_emitted_mid_run_not_replayed(runner, registry) -> None:
    """Fable review P1 #7: stages + preliminary flags exist BEFORE run completion.

    The second specialist (revenue) probes the live tracker while the run is
    still executing: it must already see the upstream stages, the first
    specialist's ``agents`` event, and that specialist's flags badged
    PRELIMINARY — proving progress is emitted mid-run, not replayed after.
    """
    from fany_agents.protocol import AgentResult

    registry.register(StubSpecialist("expense", confidence=0.9, flags=2))
    app = create_app(runner=runner)
    client = TestClient(app)
    captured: list[dict] = []

    class Probe:
        name = "revenue"

        def run(self, *, deal_id, graph_slice, rule_adjustments, rule_flags, context=None):
            run_id = (context or {}).get("run_id", "")
            captured.append(app.state.progress.snapshot(run_id))
            return AgentResult(agent_name="revenue", confidence=0.9)

    registry.register(Probe())
    r = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert r.status_code == 201, r.text

    assert captured, "revenue specialist never ran"
    snap = captured[0]
    assert snap["complete"] is False  # run still going when probed
    stages = {e["stage"] for e in snap["stages"]}
    assert {"ingested", "extracted", "linked", "agents"} <= stages
    assert any(e.get("agent") == "expense" for e in snap["stages"])
    assert snap["preliminary_flags"]
    assert all(f["status"] == "PRELIMINARY" for f in snap["preliminary_flags"])


def test_progress_sse_stream(runner, registry) -> None:
    client = _client(runner, registry)
    run_id = _run(client)
    r = client.get(f"/deals/{DEAL}/runs/{run_id}/progress/stream")
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    assert "data:" in r.text
    assert '"complete": true' in r.text


def test_diff_missing_version_404(runner, registry) -> None:
    client = _client(runner, registry)
    _run(client)
    assert (
        client.get(f"/deals/{DEAL}/diff", params={"from_version": 1, "to_version": 9}).status_code
        == 404
    )
