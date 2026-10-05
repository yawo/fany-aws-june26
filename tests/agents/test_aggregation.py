"""Aggregation: two stub agents with confidences -> aggregated confidence per formula (AGENTS_05).

AGENTS_05 success criterion: "two stub agents with confidences 0.8/0.6 ->
aggregated confidence per documented formula."

Formula (docs/confidence_model.md):
    overall = (w_agent*agent_conf + w_rule*rule_conf + w_dq*dq) / sum(weights)
with default weights agent=0.5, rule=0.3, dq=0.2.
"""

from __future__ import annotations

from fany_agents.confidence import aggregate_confidence, data_quality_signal


def _line_item(canonical: str, value: float, ifrs_conf: float = 1.0) -> dict:
    return {
        "ulid": "01J0LI0000000000000000" + canonical[:2].ljust(2, "0"),
        "label": "LineItem",
        "canonical_ifrs": canonical,
        "value": value,
        "currency": "EUR",
        "ifrs_confidence": ifrs_conf,
        "source_document_ulid": "01J0DOC000000000000000001",
        "page": 1,
    }


def test_two_stub_agents_aggregate_per_documented_formula(runner, registry) -> None:
    from tests.agents.conftest import StubSpecialist

    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=1))
    registry.register(StubSpecialist("revenue", confidence=0.6, flags=1))
    graph = {
        "nodes": [
            _line_item("OtherOperatingExpense", 100_000.0),
            _line_item("Revenue", 1_000_000.0),
        ],
        "edges": [],
    }
    state = runner.start_run("01J0DEAL000000000000000001", graph_slice=graph)
    af = state.adjusted_financials
    assert af is not None
    # agent_conf = mean(0.8, 0.6) = 0.7; rule_conf = 0.8 (no rules); dq = 1.0
    # overall = (0.5*0.7 + 0.3*0.8 + 0.2*1.0) / 1.0 = 0.35 + 0.24 + 0.20 = 0.79
    assert af["confidence"] == 0.79
    components = {c["component"]: c for c in af["components"]}
    assert components["agent"]["value"] == 0.7
    assert components["rule"]["value"] == 0.8
    assert components["data_quality"]["value"] == 1.0
    assert components["agent"]["contributed"] == 0.35
    assert components["rule"]["contributed"] == 0.24
    assert components["data_quality"]["contributed"] == 0.2


def test_aggregate_confidence_function_directly() -> None:
    graph = {"nodes": [_line_item("Revenue", 1.0, 1.0)], "edges": []}
    overall, components = aggregate_confidence(
        agent_results=[{"confidence": 0.8, "status": "ok"}, {"confidence": 0.6, "status": "ok"}],
        rule_adjustments=[],
        rule_flags=[],
        graph_slice=graph,
    )
    assert overall == 0.79
    assert {c["component"] for c in components} == {"agent", "rule", "data_quality"}


def test_empty_graph_degrades_data_quality_to_default() -> None:
    assert data_quality_signal({"nodes": [], "edges": []}) == 0.8


def test_failed_agent_contributes_zero_with_full_weight(runner, registry) -> None:
    from tests.agents.conftest import StubSpecialist

    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=1))
    registry.register(StubSpecialist("revenue", confidence=0.6, raise_on_call=True))
    graph = {
        "nodes": [
            _line_item("OtherOperatingExpense", 100_000.0),
            _line_item("Revenue", 1_000_000.0),
        ],
        "edges": [],
    }
    state = runner.start_run("01J0DEAL000000000000000002", graph_slice=graph)
    # Failed specialist => partial status + reduced confidence.
    assert state.status == "partial"
    af = state.adjusted_financials
    assert af is not None
    assert "revenue" in state.failed_agents
    # agent_conf = mean(0.8, 0.0) = 0.4; rule_conf = 0.8; dq = 1.0
    # overall = 0.5*0.4 + 0.3*0.8 + 0.2*1.0 = 0.2 + 0.24 + 0.20 = 0.64
    assert af["confidence"] == 0.64
    components = {c["component"]: c for c in af["components"]}
    assert components["agent"]["value"] == 0.4


def test_rule_outputs_feed_rule_confidence_component(runner, registry) -> None:
    from tests.agents.conftest import StubSpecialist

    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    graph = {
        "nodes": [_line_item("OtherOperatingExpense", 100_000.0)],
        "edges": [],
    }
    rule_adjustments = [
        {
            "deal_id": "01J0DEAL000000000000000003",
            "line_item_ulid": "01J0LI0000000000000000Op",
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
            "delta_amount": -100_000.0,
            "rationale": "one-off add-back",
            "confidence": 0.9,
            "ifrs_ref": "IAS 1.99",
            "source_refs": ["01J0LI0000000000000000Op"],
            "impact_estimate": 100_000.0,
        }
    ]
    state = runner.start_run(
        "01J0DEAL000000000000000003",
        graph_slice=graph,
        rule_adjustments=rule_adjustments,
    )
    af = state.adjusted_financials
    assert af is not None
    # rule_conf = 0.9 (one rule output); carried straight into adjustments.
    components = {c["component"]: c for c in af["components"]}
    assert components["rule"]["value"] == 0.9
    assert "1.0.0" in af["rule_versions"]
    assert any(a["rule_id"] == "cfi.expense.add_back.one_off" for a in af["adjustments"])
