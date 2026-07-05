"""test_screening_run: screening mode + one-click upgrade (AGENTS_24)."""

from __future__ import annotations

from typing import Any

from fany_agents import create_app
from fany_agents.protocol import AgentResult
from fastapi.testclient import TestClient

from tests.agents.conftest import StubSpecialist, pl_graph

DEAL = "01J0DEAL000000000000000001"


class _TierCapturingSpecialist:
    """Records the ``llm_category`` its context carried (AGENTS_24)."""

    def __init__(self, name: str, sink: dict[str, Any]) -> None:
        self.name = name
        self._sink = sink

    def run(self, *, deal_id, graph_slice, rule_adjustments, rule_flags, context=None):
        self._sink["llm_category"] = (context or {}).get("llm_category")
        return AgentResult(agent_name=self.name, confidence=0.9, rationale="ok")


def _client(runner, registry):
    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1, flags=1))
    return TestClient(create_app(runner=runner))


def test_screening_run_consumes_fractional_credit(runner, registry) -> None:
    client = _client(runner, registry)
    r = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "screening"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["mode"] == "screening"
    assert body["deal_credit_fraction"] == 0.1
    assert body["status"] == "completed"


def test_full_run_consumes_whole_credit(runner, registry) -> None:
    client = _client(runner, registry)
    r = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert r.json()["mode"] == "full"
    assert r.json()["deal_credit_fraction"] == 1.0


def test_upgrade_converts_to_full_and_versions_carry_over(runner, registry) -> None:
    client = _client(runner, registry)
    # Screen first (version 1)...
    client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "screening"},
    )
    # ...then one-click upgrade to full (version 2, parent = 1).
    up = client.post(f"/deals/{DEAL}/upgrade", json={"graph_slice": pl_graph()})
    assert up.status_code == 201
    assert up.json()["mode"] == "full"
    # AGENTS_24 upgrade credit note: the 0.1 spent on the screen is credited back,
    # so screening (0.1) + upgrade (0.9) = 1.0 total, not 1.1 (no double-charge).
    assert up.json()["deal_credit_fraction"] == 0.9

    versions = client.get(f"/deals/{DEAL}/versions").json()["versions"]
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[1]["parent_version"] == 1


def test_completion_forwards_benchmarks_when_dims_supplied(runner, registry) -> None:
    from fany_agents import create_app

    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=2, flags=0))
    captured: list[dict] = []
    app = create_app(runner=runner, benchmark_sink=captured.append)
    client = TestClient(app)

    r = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "sector": "software", "size_band": "50-250m"},
    )
    assert r.status_code == 201
    assert len(captured) == 1
    payload = captured[0]
    assert payload["sector"] == "software"
    assert payload["size_band"] == "50-250m"
    assert len(payload["adjustments"]) == 2
    # Anonymised: the payload carries dims + adjustments, never a company name.
    assert "company" not in payload and "name" not in payload


def test_completion_skips_benchmarks_without_dims(runner, registry) -> None:
    from fany_agents import create_app

    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    captured: list[dict] = []
    client = TestClient(create_app(runner=runner, benchmark_sink=captured.append))
    client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert captured == []  # no sector/size_band -> nothing recorded


def test_upgrade_also_records_benchmarks(runner, registry) -> None:
    from fany_agents import create_app

    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    captured: list[dict] = []
    client = TestClient(create_app(runner=runner, benchmark_sink=captured.append))
    client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "screening", "sector": "sw", "size_band": "s"},
    )
    before = len(captured)
    client.post(
        f"/deals/{DEAL}/upgrade",
        json={"graph_slice": pl_graph(), "sector": "sw", "size_band": "s"},
    )
    # The upgrade's full run also fed the corpus (not just the initial screen).
    assert len(captured) == before + 1


def test_screening_run_dispatches_specialists_in_fast_extract_tier(runner, registry) -> None:
    """AGENTS_24: the policy's fast_extract tier reaches the specialist context."""
    sink: dict[str, Any] = {}
    registry.register(_TierCapturingSpecialist("expense", sink))
    client = TestClient(create_app(runner=runner))
    r = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": pl_graph(), "mode": "screening"},
    )
    assert r.status_code == 201
    assert sink["llm_category"] == "fast_extract"


def test_full_run_dispatches_specialists_in_judgment_tier(runner, registry) -> None:
    sink: dict[str, Any] = {}
    registry.register(_TierCapturingSpecialist("expense", sink))
    client = TestClient(create_app(runner=runner))
    r = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": pl_graph()})
    assert r.status_code == 201
    assert sink["llm_category"] == "judgment"


def test_screening_caps_document_set(runner, registry) -> None:
    client = _client(runner, registry)
    # A 12-document data room in screening mode must not fail; the cap (<=10) is
    # applied to the graph slice before the specialists run.
    slice_ = pl_graph()
    slice_["nodes"].extend(
        {"ulid": f"01J0DOC{i:018d}", "label": "SourceDocument", "name": f"doc{i}"}
        for i in range(12)
    )
    r = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": slice_, "mode": "screening"},
    )
    assert r.status_code == 201 and r.json()["status"] == "completed"
