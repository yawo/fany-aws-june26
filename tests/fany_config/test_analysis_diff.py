"""test_analysis_diff: structured delta between two analysis versions (AGENTS_23)."""

from __future__ import annotations

from fany_config import (
    AdjustedFinancials,
    AdjustmentLine,
    FlagLine,
    ReportedFinancials,
    diff_analyses,
)

DEAL = "01J0DEAL000000000000000001"


def _adj(line: str, delta: float, *, rule: str = "R1", rationale: str = "x") -> AdjustmentLine:
    return AdjustmentLine(
        deal_id=DEAL,
        line_item_ulid=line,
        delta_amount=delta,
        rationale=rationale,
        confidence=0.9,
        rule_id=rule,
        agent_name="expense",
    )


def _flag(target: str, category: str) -> FlagLine:
    return FlagLine(
        deal_id=DEAL,
        target_ulid=target,
        category=category,
        materiality="high",
        confidence=0.8,
        recommended_verification="ask management",
    )


def _af(ebitda: float, adjustments: list, flags: list, conf: float = 0.9) -> AdjustedFinancials:
    return AdjustedFinancials(
        deal_id=DEAL,
        run_id="run",
        reported=ReportedFinancials(deal_id=DEAL, ebitda=15.0),
        adjusted=ReportedFinancials(deal_id=DEAL, ebitda=ebitda),
        adjustments=adjustments,
        flags=flags,
        confidence=conf,
    )


def test_diff_captures_added_removed_changed_and_metrics() -> None:
    v1 = _af(
        14.2,
        [_adj("L1", -1.0), _adj("L2", -0.5)],
        [_flag("F1", "related_party")],
    )
    v2 = _af(
        12.9,
        [_adj("L1", -2.3), _adj("L3", -0.4)],  # L1 changed, L2 removed, L3 added
        [_flag("F1", "related_party"), _flag("F2", "going_concern")],  # F2 opened
        conf=0.85,
    )

    d = diff_analyses(v1, v2, from_version=1, to_version=2)

    assert {a.line_item_ulid for a in d.adjustments_added} == {"L3"}
    assert {a.line_item_ulid for a in d.adjustments_removed} == {"L2"}
    assert len(d.adjustments_changed) == 1
    ch = d.adjustments_changed[0]
    assert ch.line_item_ulid == "L1" and ch.from_delta == -1.0 and ch.to_delta == -2.3

    assert {f.category for f in d.flags_opened} == {"going_concern"}
    assert d.flags_closed == []

    ebitda = next(m for m in d.metric_deltas if m.name == "adjusted_ebitda")
    assert ebitda.from_value == 14.2 and ebitda.to_value == 12.9
    assert abs(ebitda.delta - (-1.3)) < 1e-9


def test_collision_on_same_line_rule_agent_does_not_drop_adjustment() -> None:
    # Two adjustments on the same line/rule/agent differing only in rationale
    # (finalise allows this). Neither must silently vanish from the diff.
    v1 = _af(14.0, [], [])
    a = _adj("L1", -1.0, rationale="one-off restructuring")
    b = _adj("L1", -2.0, rationale="separate legal provision")
    v2 = _af(12.0, [a, b], [])
    d = diff_analyses(v1, v2, from_version=1, to_version=2)
    added_ulids = {x.line_item_ulid for x in d.adjustments_added}
    # Both survive (both are 'added' here); count reflects both, not one.
    assert len(d.adjustments_added) == 2
    assert added_ulids == {"L1"}


def test_diff_closes_resolved_flag() -> None:
    v1 = _af(14.0, [], [_flag("F1", "related_party")])
    v2 = _af(14.0, [], [])
    d = diff_analyses(v1, v2, from_version=1, to_version=2)
    assert {f.target_ulid for f in d.flags_closed} == {"F1"}
    assert d.flags_opened == []
