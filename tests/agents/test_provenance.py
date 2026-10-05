"""Provenance: every specialist output has non-empty source_refs (AGENTS_06).

AGENTS_06 success criterion: "Every adjustment/flag carries ``source_refs[]``
with verbatim quotes." This walks the five specialists against a rich fixture
deal and asserts no adjustment/flag leaves the agent without a source_ref.
"""

from __future__ import annotations

from fany_agents.specialists import (
    BalanceSheetQualitySpecialist,
    ExpenseNormalisationSpecialist,
    ManagementIntegritySpecialist,
    RevenueRecognitionSpecialist,
    WorkingCapitalSpecialist,
)

from tests.agents.conftest_agents06 import DOC_ULID, _li, _qualifies


def _rich_fixture() -> dict:
    revenue_ulid = "01J0LI0000000000000000REV"
    expense_ulid = "01J0LI0000000000000000EXP"
    receivables_ulid = "01J0LI0000000000000000REC"
    goodwill_ulid = "01J0LI0000000000000000GW"
    statement_ulid = "01J0MS0000000000000000001"
    footnote_ulid = "01J0FN0000000000000000FN"
    return {
        "nodes": [
            _li(
                revenue_ulid,
                "Revenue",
                10_000_000.0,
                extra={"related_party_amount": 2_500_000.0, "prior_value": 8_000_000.0},
            ),
            _li(expense_ulid, "OtherOperatingExpense", 250_000.0, extra={"one_off": True}),
            _li(
                receivables_ulid,
                "TradeReceivables",
                4_000_000.0,
                statement_kind="bs",
                extra={"prior_value": 1_200_000.0},
            ),
            _li("01J0LI0000000000000000REV2", "Revenue", 16_000_000.0),
            _li(goodwill_ulid, "Goodwill", 6_000_000.0, statement_kind="bs"),
            _li(
                "01J0LI0000000000000000EQ",
                "EquityAttributableToShareholders",
                10_000_000.0,
                statement_kind="bs",
            ),
            {
                "ulid": statement_ulid,
                "label": "ManagementStatement",
                "name": "Revenue grew 30%",
                "source_document_ulid": DOC_ULID,
                "page": 2,
                "extra": {"text": "We grew revenue 30% year on year."},
            },
            {
                "ulid": footnote_ulid,
                "label": "Footnote",
                "name": "Related-party note",
                "source_document_ulid": DOC_ULID,
                "page": 5,
                "extra": {"text": "Revenue comprises EUR 2.5m from related parties."},
            },
        ],
        "edges": [
            _qualifies(
                revenue_ulid, footnote_ulid, "Revenue comprises EUR 2.5m from related parties."
            ),
            _qualifies(revenue_ulid, statement_ulid, "We grew revenue 30% year on year."),
        ],
    }


def _rule_outputs() -> tuple[list[dict], list[dict]]:
    adjustments = [
        {
            "deal_id": "01J0DEAL",
            "line_item_ulid": "01J0LI0000000000000000EXP",
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
            "delta_amount": -250_000.0,
            "rationale": "one-off",
            "confidence": 0.9,
            "ifrs_ref": "IAS 1.99",
            "source_refs": ["01J0LI0000000000000000EXP"],
            "impact_estimate": 250_000.0,
        }
    ]
    flags = [
        {
            "deal_id": "01J0DEAL",
            "target_ulid": "01J0LI0000000000000000REV",
            "rule_id": "cfi.revenue.related_party_concentration",
            "rule_version": "1.0.0",
            "category": "related_party_concentration",
            "materiality": "high",
            "confidence": 0.85,
            "recommended_verification": "verify",
            "ifrs_ref": "IAS 24",
            "source_refs": ["01J0LI0000000000000000REV"],
        },
        {
            "deal_id": "01J0DEAL",
            "target_ulid": "01J0LI0000000000000000GW",
            "rule_id": "cfi.balance_sheet.goodwill_impairment_signal",
            "rule_version": "1.0.0",
            "category": "goodwill_impairment_risk",
            "materiality": "high",
            "confidence": 0.8,
            "recommended_verification": "verify",
            "ifrs_ref": "IAS 36",
            "source_refs": ["01J0LI0000000000000000GW"],
        },
        {
            "deal_id": "01J0DEAL",
            "target_ulid": "01J0LI0000000000000000REC",
            "rule_id": "cfi.working_capital.dso_deterioration",
            "rule_version": "1.0.0",
            "category": "dso_deterioration",
            "materiality": "high",
            "confidence": 0.75,
            "recommended_verification": "verify",
            "ifrs_ref": "IFRS 15",
            "source_refs": ["01J0LI0000000000000000REC"],
        },
        {
            "deal_id": "01J0DEAL",
            "target_ulid": "01J0LI0000000000000000AF",
            "rule_id": "cfi.management.auditor_change",
            "rule_version": "1.0.0",
            "category": "auditor_change",
            "materiality": "high",
            "confidence": 0.9,
            "recommended_verification": "verify",
            "ifrs_ref": "ISA 560",
            "source_refs": ["01J0LI0000000000000000AF"],
        },
    ]
    return adjustments, flags


def test_every_specialist_output_has_non_empty_source_refs() -> None:
    graph = _rich_fixture()
    adjustments, flags = _rule_outputs()
    specialists = [
        RevenueRecognitionSpecialist(),
        ExpenseNormalisationSpecialist(),
        WorkingCapitalSpecialist(),
        BalanceSheetQualitySpecialist(),
        ManagementIntegritySpecialist(),
    ]
    for specialist in specialists:
        result = specialist.run(
            deal_id="01J0DEAL000000000000000001",
            graph_slice=graph,
            rule_adjustments=adjustments,
            rule_flags=flags,
        )
        assert result.status == "ok", f"{specialist.name} failed: {result.error}"
        for adj in result.adjustments:
            assert adj.source_refs, f"{specialist.name} adjustment missing source_refs"
            assert adj.rationale, f"{specialist.name} adjustment missing rationale"
        for flag in result.flags:
            assert flag.source_refs, f"{specialist.name} flag {flag.category} missing source_refs"
            assert (
                flag.recommended_verification
            ), f"{specialist.name} flag {flag.category} missing recommended_verification"


def test_every_flag_has_recommended_verification() -> None:
    graph = _rich_fixture()
    adjustments, flags = _rule_outputs()
    for specialist in [
        RevenueRecognitionSpecialist(),
        ExpenseNormalisationSpecialist(),
        WorkingCapitalSpecialist(),
        BalanceSheetQualitySpecialist(),
        ManagementIntegritySpecialist(),
    ]:
        result = specialist.run(
            deal_id="01J0DEAL000000000000000002",
            graph_slice=graph,
            rule_adjustments=adjustments,
            rule_flags=flags,
        )
        for flag in result.flags:
            assert (
                flag.recommended_verification
            ), f"{specialist.name} flag {flag.category} missing recommended_verification"
