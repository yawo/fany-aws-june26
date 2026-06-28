"""Confidence aggregation unit tests (AGENTS_05).

Directly exercises :mod:`fany_agents.confidence` against the documented
formula in ``docs/confidence_model.md`` (component weights, data-quality
recency penalty, rule-confidence neutral default, failed-agent zeroing).
"""

from __future__ import annotations

from fany_agents.confidence import (
    DEFAULT_WEIGHTS,
    aggregate_confidence,
    data_quality_signal,
    rule_confidence,
)


def _li(canonical: str, value: float, ifrs_conf: float = 1.0, source: bool = True) -> dict:
    node = {
        "ulid": "01J0LI0000000000000000" + canonical[:2].ljust(2, "0"),
        "label": "LineItem",
        "canonical_ifrs": canonical,
        "value": value,
        "ifrs_confidence": ifrs_conf,
    }
    if source:
        node["source_document_ulid"] = "01J0DOC000000000000000001"
    return node


def test_default_weights_sum_to_one() -> None:
    assert DEFAULT_WEIGHTS["agent"] == 0.5
    assert DEFAULT_WEIGHTS["rule"] == 0.3
    assert DEFAULT_WEIGHTS["data_quality"] == 0.2
    assert sum(DEFAULT_WEIGHTS.values()) == 1.0


def test_aggregate_matches_documented_formula() -> None:
    overall, components = aggregate_confidence(
        agent_results=[{"confidence": 0.8, "status": "ok"}, {"confidence": 0.6, "status": "ok"}],
        rule_adjustments=[],
        rule_flags=[],
        graph_slice={"nodes": [_li("Revenue", 1.0)], "edges": []},
    )
    # agent=0.7, rule=0.8 (empty -> neutral), dq=1.0
    # 0.5*0.7 + 0.3*0.8 + 0.2*1.0 = 0.79
    assert overall == 0.79
    comps = {c["component"]: c for c in components}
    assert comps["agent"]["value"] == 0.7
    assert comps["rule"]["value"] == 0.8
    assert comps["data_quality"]["value"] == 1.0


def test_failed_agent_zeroes_agent_component() -> None:
    overall, components = aggregate_confidence(
        agent_results=[
            {"confidence": 0.8, "status": "ok"},
            {"confidence": 0.6, "status": "failed"},
        ],
        rule_adjustments=[],
        rule_flags=[],
        graph_slice={"nodes": [_li("Revenue", 1.0)], "edges": []},
    )
    # agent = mean(0.8, 0.0) = 0.4
    comps = {c["component"]: c for c in components}
    assert comps["agent"]["value"] == 0.4
    assert overall == round(0.5 * 0.4 + 0.3 * 0.8 + 0.2 * 1.0, 4)


def test_rule_confidence_uses_rule_outputs() -> None:
    assert rule_confidence([{"confidence": 0.9}, {"confidence": 0.7}], []) == 0.8
    assert rule_confidence([], []) == 0.8  # neutral default


def test_data_quality_recency_penalty_when_source_missing() -> None:
    full = data_quality_signal({"nodes": [_li("Revenue", 1.0, source=True)], "edges": []})
    no_source = data_quality_signal({"nodes": [_li("Revenue", 1.0, source=False)], "edges": []})
    assert full == 1.0
    assert no_source == 0.9  # 1.0 * 0.9 recency penalty


def test_custom_weights_override_defaults() -> None:
    overall, components = aggregate_confidence(
        agent_results=[{"confidence": 1.0, "status": "ok"}],
        rule_adjustments=[],
        rule_flags=[],
        graph_slice={"nodes": [], "edges": []},
        weights={"agent": 1.0, "rule": 0.0, "data_quality": 0.0},
    )
    # Only agent component, value=1.0, weight normalised to 1.0 -> overall 1.0
    assert overall == 1.0
    comps = {c["component"]: c for c in components}
    assert comps["agent"]["weight"] == 1.0
    assert comps["rule"]["weight"] == 0.0
    assert comps["data_quality"]["weight"] == 0.0


def test_overall_clamped_to_unit_interval() -> None:
    overall, _ = aggregate_confidence(
        agent_results=[{"confidence": 5.0, "status": "ok"}],
        rule_adjustments=[{"confidence": 9.0}],
        rule_flags=[],
        graph_slice={"nodes": [_li("Revenue", 1.0, ifrs_conf=2.0)], "edges": []},
    )
    assert 0.0 <= overall <= 1.0
