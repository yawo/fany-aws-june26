"""Balance sheet quality specialist: goodwill fixture -> flag (AGENTS_06).

AGENTS_06 success criteria:
- Balance-sheet agent flags a goodwill impairment signal.
- Off-balance-sheet exposure from disclosures -> flag.
- Every adjustment/flag carries ``source_refs[]``.
"""

from __future__ import annotations

from fany_agents.specialists import BalanceSheetQualitySpecialist

from tests.agents.conftest_agents06 import DOC_ULID, _li


def _goodwill_fixture() -> dict:
    goodwill_ulid = "01J0LI0000000000000000GW"
    return {
        "nodes": [
            _li(goodwill_ulid, "Goodwill", 6_000_000.0, statement_kind="bs"),
            _li(
                "01J0LI0000000000000000EQ",
                "EquityAttributableToShareholders",
                10_000_000.0,
                statement_kind="bs",
            ),
        ],
        "edges": [],
    }


def _off_balance_fixture() -> dict:
    disclosure_ulid = "01J0DS0000000000000000OBS"
    return {
        "nodes": [
            {
                "ulid": disclosure_ulid,
                "label": "Disclosure",
                "name": "Contingent liability",
                "source_document_ulid": DOC_ULID,
                "page": 9,
                "extra": {
                    "text": "The group has an undisclosed third-party acquirer contingent liability.",
                },
            },
        ],
        "edges": [],
    }


def test_balance_sheet_flags_goodwill_impairment_signal() -> None:
    agent = BalanceSheetQualitySpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000001",
        graph_slice=_goodwill_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    flags = [f for f in result.flags if f.category == "goodwill_impairment_risk"]
    assert flags, "expected a goodwill impairment signal flag"
    flag = flags[0]
    assert flag.ifrs_ref == "IAS 36"
    assert flag.recommended_verification
    assert "01J0LI0000000000000000GW" in flag.source_refs
    # Goodwill/equity = 60% -> critical severity (critical_flag LLM path used).
    assert flag.materiality == "critical"


def test_balance_sheet_flags_off_balance_disclosure() -> None:
    agent = BalanceSheetQualitySpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000002",
        graph_slice=_off_balance_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    flags = [f for f in result.flags if f.category == "off_balance_sheet"]
    assert flags, "expected an off-balance-sheet exposure flag"
    flag = flags[0]
    assert flag.ifrs_ref == "IFRS 7"
    assert flag.recommended_verification
    assert "01J0DS0000000000000000OBS" in flag.source_refs


def test_balance_sheet_aggregates_rule_goodwill_flag() -> None:
    agent = BalanceSheetQualitySpecialist()
    rule_flag = {
        "deal_id": "01J0DEAL000000000000000003",
        "target_ulid": "01J0LI0000000000000000GW",
        "rule_id": "cfi.balance_sheet.goodwill_impairment_signal",
        "rule_version": "1.0.0",
        "category": "goodwill_impairment_risk",
        "materiality": "high",
        "confidence": 0.8,
        "recommended_verification": "perform impairment test",
        "ifrs_ref": "IAS 36",
        "source_refs": ["01J0LI0000000000000000GW"],
    }
    result = agent.run(
        deal_id="01J0DEAL000000000000000003",
        graph_slice=_goodwill_fixture(),
        rule_adjustments=[],
        rule_flags=[rule_flag],
    )
    rule_flags = [
        f for f in result.flags if f.rule_id == "cfi.balance_sheet.goodwill_impairment_signal"
    ]
    assert rule_flags
    assert "goodwill/equity" in rule_flags[0].recommended_verification.lower()


def test_balance_sheet_no_firing_on_clean_graph() -> None:
    agent = BalanceSheetQualitySpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000004",
        graph_slice={"nodes": [], "edges": []},
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.status == "ok"
    assert result.flags == []
