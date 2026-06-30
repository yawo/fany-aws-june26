"""Confidence aggregation (AGENTS_05).

Combines three components per AGENTS_05:
  1. per-agent confidence (specialists' self-reported confidence),
  2. rule confidence (from AGENTS_04, weighted by rule confidence_weight),
  3. data-quality signals (extractor confidence + source recency, surfaced by
     the graph slice).

The formula is documented in ``docs/confidence_model.md`` and every component
weight is recorded on the audit trail so the aggregation is explainable (EU AI
Act posture: "Confidence aggregation must be explainable — per-component
weights in the audit trail").

A specialist failing contributes a zero with a reduced weight (its mass is
not dropped, otherwise a single failure would inflate the survivors' share).
"""

from __future__ import annotations

from typing import Any

#: Default weights (sum to 1.0). Tunable per-deal via context.
DEFAULT_WEIGHTS: dict[str, float] = {
    "agent": 0.5,
    "rule": 0.3,
    "data_quality": 0.2,
}


def data_quality_signal(graph_slice: dict[str, Any]) -> float:
    """Aggregate data-quality from the graph slice's line items.

    Mirrors :mod:`fany_rules.confidence.data_quality_signal` but averaged over
    the deal's line items so a single low-confidence extraction does not sink
    the whole run.
    """
    nodes = graph_slice.get("nodes", [])
    if not isinstance(nodes, list) or not nodes:
        return 0.8
    scores: list[float] = []
    for node in nodes:
        if not isinstance(node, dict) or node.get("label") != "LineItem":
            continue
        score = 0.8
        ifrs_conf = node.get("ifrs_confidence")
        if isinstance(ifrs_conf, int | float):
            score = float(ifrs_conf)
        if not node.get("source_document_ulid"):
            score *= 0.9
        scores.append(max(0.0, min(1.0, score)))
    if not scores:
        return 0.8
    return sum(scores) / len(scores)


def rule_confidence(
    rule_adjustments: list[dict[str, Any]],
    rule_flags: list[dict[str, Any]],
) -> float:
    """Mean confidence across the rule outputs feeding this run.

    An empty rule set (no rules fired) degrades to a neutral 0.8: rules neither
    boost nor sink confidence when they contributed nothing.
    """
    confidences: list[float] = []
    for item in [*rule_adjustments, *rule_flags]:
        conf = item.get("confidence")
        if isinstance(conf, int | float):
            confidences.append(float(conf))
    if not confidences:
        return 0.8
    return sum(confidences) / len(confidences)


def aggregate_confidence(
    *,
    agent_results: list[dict[str, Any]],
    rule_adjustments: list[dict[str, Any]],
    rule_flags: list[dict[str, Any]],
    graph_slice: dict[str, Any],
    weights: dict[str, float] | None = None,
) -> tuple[float, list[dict[str, Any]]]:
    """Combine per-agent + rule + data-quality confidence.

    Returns ``(overall_confidence, components)`` where ``components`` is the
    per-component breakdown recorded on the audit trail (explainability).
    A failed specialist contributes ``0.0`` confidence with full weight kept
    (so its failure lowers overall confidence rather than redistributing its
    mass to survivors).
    """
    w = {**DEFAULT_WEIGHTS, **(weights or {})}

    # Per-agent: mean of self-reported confidences; failed agents contribute 0.
    agent_values: list[float] = []
    for result in agent_results:
        if result.get("status") == "failed":
            agent_values.append(0.0)
            continue
        conf = result.get("confidence")
        if isinstance(conf, int | float):
            agent_values.append(float(conf))
    agent_component = sum(agent_values) / len(agent_values) if agent_values else 0.8

    rule_component = rule_confidence(rule_adjustments, rule_flags)
    dq_component = data_quality_signal(graph_slice)

    # Weighted combination; normalise weights in case a caller overrode them.
    total_weight = w["agent"] + w["rule"] + w["data_quality"]
    if total_weight <= 0:
        total_weight = 1.0
    overall = (
        w["agent"] * agent_component + w["rule"] * rule_component + w["data_quality"] * dq_component
    ) / total_weight

    components = [
        {
            "component": "agent",
            "value": round(agent_component, 4),
            "weight": round(w["agent"] / total_weight, 4),
            "contributed": round(w["agent"] * agent_component / total_weight, 4),
        },
        {
            "component": "rule",
            "value": round(rule_component, 4),
            "weight": round(w["rule"] / total_weight, 4),
            "contributed": round(w["rule"] * rule_component / total_weight, 4),
        },
        {
            "component": "data_quality",
            "value": round(dq_component, 4),
            "weight": round(w["data_quality"] / total_weight, 4),
            "contributed": round(w["data_quality"] * dq_component / total_weight, 4),
        },
    ]
    return round(max(0.0, min(1.0, overall)), 4), components


def quality_of_earnings_rating(confidence_scores: dict[str, float]) -> str:
    """Rate quality-of-earnings from specialist confidence scores.

    - HIGH: all scores >= 0.7
    - LOW: any score < 0.4
    - MEDIUM: otherwise
    """
    # ponytail: simple threshold scan, no fancy stats
    if not confidence_scores:
        return "MEDIUM"
    values = list(confidence_scores.values())
    if any(v < 0.4 for v in values):
        return "LOW"
    if all(v >= 0.7 for v in values):
        return "HIGH"
    return "MEDIUM"


__all__ = [
    "DEFAULT_WEIGHTS",
    "aggregate_confidence",
    "data_quality_signal",
    "quality_of_earnings_rating",
    "rule_confidence",
]
