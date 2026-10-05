"""Specialist LLM verdicts are used, not discarded (REVIEW_OPUS_OCT C5, M-Real gate #4).

Every ``judgment`` / ``critical_flag`` call a specialist pays for goes through
``BaseSpecialist.assess``: the parsed ``RISK=`` verdict sets the flag's
severity (within one band of the deterministic baseline) and confidence, and
the rationale lands in the red-flags report with the prompt+response hash.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_agents.protocol import Flag
from fany_agents.specialists import default_registry
from fany_agents.specialists.base import apply_verdict, parse_verdict


def _flag(materiality: str = "high", confidence: float = 0.8) -> Flag:
    return Flag(
        target_ulid="T",
        category="c",
        materiality=materiality,
        confidence=confidence,
        recommended_verification="Check it.",
    )


def test_parse_verdict() -> None:
    assert parse_verdict("RISK=High;RATIONALE=cash lags revenue") == ("high", "cash lags revenue")
    assert parse_verdict("RISK=low;ACTION=confirm with bank") == ("low", "confirm with bank")
    assert parse_verdict("no structured answer") is None
    assert parse_verdict("") is None


@pytest.mark.parametrize(
    ("risk", "critical", "baseline", "expected"),
    [
        ("high", False, "high", "high"),
        ("medium", False, "high", "medium"),
        ("low", False, "high", "medium"),  # at most one band below the detection
        ("low", False, "medium", "low"),
        ("high", True, "high", "critical"),  # critical_flag confirms the escalation
        ("low", True, "critical", "high"),  # ...or vetoes it
        ("medium", True, "critical", "high"),
    ],
)
def test_verdict_sets_materiality_within_one_band(
    risk: str, critical: bool, baseline: str, expected: str
) -> None:
    out = apply_verdict(_flag(baseline), (risk, "why"), critical=critical, ref="abc123")
    assert out.materiality == expected
    assert f"LLM assessment (risk={risk}, ref abc123): why." in out.recommended_verification


def test_verdict_moves_confidence_and_no_verdict_changes_nothing() -> None:
    assert apply_verdict(_flag(), ("high", ""), critical=False, ref="r").confidence == 0.85
    assert apply_verdict(_flag(), ("low", ""), critical=False, ref="r").confidence == 0.6
    untouched = _flag()
    assert apply_verdict(untouched, None, critical=False, ref="r") == untouched


#: A slice that trips every LLM-graded specialist check (2018 headline period).
SLICE: dict[str, Any] = {
    "nodes": [
        {
            "ulid": "REV18",
            "label": "LineItem",
            "canonical_ifrs": "Revenue",
            "value": 2000.0,
            "period": "2018",
            "statement_kind": "pl",
            "extra": {"prior_value": 1750.0, "related_party_amount": 600.0},
        },
        {
            "ulid": "CFO18",
            "label": "LineItem",
            "canonical_ifrs": "CashFlowFromOperatingActivities",
            "value": 170.0,
            "period": "2018",
            "statement_kind": "cf",
            "extra": {"prior_value": 180.0},
        },
        {
            "ulid": "TR18",
            "label": "LineItem",
            "canonical_ifrs": "TradeReceivables",
            "value": 800.0,
            "period": "2018",
            "statement_kind": "bs",
            "extra": {"prior_value": 300.0},
        },
        {
            "ulid": "GW18",
            "label": "LineItem",
            "canonical_ifrs": "Goodwill",
            "value": 1100.0,
            "period": "2018",
        },
        {
            "ulid": "EQ18",
            "label": "LineItem",
            "canonical_ifrs": "TotalEquity",
            "value": 1000.0,
            "period": "2018",
        },
        {
            "ulid": "FN1",
            "label": "Footnote",
            "name": "Auditor's report",
            "extra": {"text": "Auditor's report - we were unable to obtain sufficient evidence."},
        },
        {
            "ulid": "MS1",
            "label": "ManagementStatement",
            "name": "MD&A",
            "extra": {"text": "We grew revenue 45% year on year."},
        },
    ],
    "edges": [],
}
RULE_FLAGS = [
    {
        "target_ulid": "REV18",
        "category": "related_party_concentration",
        "materiality": "high",
        "confidence": 0.85,
        "rule_id": "cfi.revenue.related_party_concentration",
        "rule_version": "1.1.0",
    }
]


def _run_all(judgment_fn: Any) -> dict[str, Flag]:
    flags: dict[str, Flag] = {}
    registry = default_registry(judgment_fn=judgment_fn)
    for name in ("revenue", "expense", "working_capital", "balance_sheet", "management"):
        result = registry.get(name).run(
            deal_id="D", graph_slice=SLICE, rule_adjustments=[], rule_flags=RULE_FLAGS
        )
        assert result.status != "failed", result.error
        for flag in result.flags:
            flags[f"{name}:{flag.category}:{flag.target_ulid}"] = flag
    return flags


def test_every_paid_llm_call_changes_the_flag_it_graded() -> None:
    calls: list[str] = []

    def stub(category: str, messages: list[dict[str, str]]) -> str:
        calls.append(category)
        return "RISK=low;RATIONALE=stub reason"

    baseline = _run_all(None)
    graded = _run_all(stub)
    assert set(graded) == set(baseline)
    assessed = {k: f for k, f in graded.items() if "LLM assessment" in f.recommended_verification}
    # One graded flag per call: nothing paid for is thrown away.
    assert len(calls) == len(assessed) >= 6
    assert {"judgment", "critical_flag"} <= set(calls)
    for key, flag in assessed.items():
        before = baseline[key]
        assert (flag.materiality, flag.confidence) != (before.materiality, before.confidence), key
        assert "stub reason" in flag.recommended_verification
