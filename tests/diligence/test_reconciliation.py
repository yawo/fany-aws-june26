"""DD Milestone 7: deterministic reconciliation engine fixtures.

Workbooks are built in-code with openpyxl; expected differences are
hand-calculated. Supported format claim: .xlsx in the declared shape only.
"""

from __future__ import annotations

import copy
import io
from decimal import Decimal
from typing import Any

import pytest
from fany_agents.diligence.runner import execute_diligence
from fany_config.adjusted_financials import (
    AdjustedFinancials,
    AdjustmentLine,
    ReportedFinancials,
)
from fany_config.diligence import ConclusionStatus, StageStatus, WorkstreamId
from fany_config.reconciliation import (
    AccountMapping,
    CheckStatus,
    MappingStatus,
    ReconciliationAssessment,
    Reliability,
)
from fany_diligence import parse_workbook, reconcile_workbooks
from fany_diligence.mapping import map_record
from fany_diligence.tieouts import run_tieouts
from fany_ingestion.extractor import extract
from openpyxl import Workbook
from pydantic import ValidationError

DOC = "01J0DOC0000000000000000001"


def _bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _tb(rows: list[list[Any]], *, meta: list[Any] | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "TB"
    ws.append(meta if meta is not None else ["currency=EUR", "scale=1", "period=2024-12"])
    ws.append(["account_code", "account_label", "debit", "credit", "row_type"])
    for row in rows:
        ws.append(row)
    return _bytes(wb)


BALANCED = [
    ["512000", "Banque", 1000, None, "detail"],
    ["411000", "Clients", 500, None, "detail"],
    ["101000", "Capital", None, 900, "detail"],
    ["401000", "Fournisseurs", None, 600, "detail"],
]


def _monthly(sheet: str, rows: list[list[Any]], periods: list[str]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(["currency=EUR", "scale=1"])
    ws.append(["account_code", "account_label", *periods])
    for row in rows:
        ws.append(row)
    return _bytes(wb)


def _assess(content: bytes, name: str = "wb.xlsx", **kw: Any) -> ReconciliationAssessment:
    return reconcile_workbooks([parse_workbook(content, name, document_id=DOC)], **kw)


def _check(assessment: ReconciliationAssessment, kind: str) -> Any:
    return next(c for c in assessment.checks if c.kind == kind)


def test_balanced_trial_balance_high_reliability() -> None:
    parsed = parse_workbook(_tb(BALANCED), "tb.xlsx", document_id=DOC)
    assert parsed.exceptions == []
    assert parsed.records[0].sheet == "TB"
    assert parsed.records[0].cell_range == "A3:E3"
    assert parsed.records[0].amount == "1000"
    assessment = _assess(_tb(BALANCED), expected_periods=["2024-12"])
    check = _check(assessment, "tb_debit_credit")
    assert (check.left, check.right, check.difference) == ("1500", "1500", "0")
    assert check.status is CheckStatus.PASS
    assert check.input_cell_refs and check.tolerance_abs == "1.500"
    assert assessment.reliability is Reliability.HIGH
    assert assessment.coverage == 1.0
    assert assessment.conditional is False


def test_unbalanced_hand_calculated_difference_and_records_unchanged() -> None:
    rows = [row[:] for row in BALANCED]
    rows[0][2] = 1250  # debit 1750 vs credit 1500 -> difference 250
    parsed = parse_workbook(_tb(rows), "tb.xlsx", document_id=DOC)
    before = copy.deepcopy([r.model_dump(mode="json") for r in parsed.records])
    assessment = reconcile_workbooks([parsed])
    check = _check(assessment, "tb_debit_credit")
    assert check.difference == "250"
    assert check.status is CheckStatus.FAIL
    assert assessment.reliability is Reliability.LOW
    assert assessment.conditional is True
    assert [r.model_dump(mode="json") for r in assessment.records] == before


def test_bs_equation_mismatch_and_total_assets_trap() -> None:
    content = _monthly(
        "BS",
        [
            ["512000", "Banque", 1000],
            [None, "Total assets", 1000],  # subtotal must not double-count
            ["101000", "Capital", 700],
            ["401000", "Fournisseurs", 200],
        ],
        ["2024-12"],
    )
    assessment = _assess(content)
    check = _check(assessment, "bs_equation")
    # assets detail 1000 vs equity+liabilities 900 -> difference 100
    assert (check.left, check.right, check.difference) == ("1000", "900", "100")
    assert check.status is CheckStatus.FAIL
    assert assessment.reliability is Reliability.LOW


def test_monthly_to_annual_pl_and_sign_preserved() -> None:
    content = _monthly(
        "PL",
        [
            ["701000", "Ventes", 100, 200, 300],
            ["641000", "Salaires", -40, -60, -100],
        ],
        ["2024-01", "2024-02", "2024"],
    )
    assessment = _assess(content)
    checks = [c for c in assessment.checks if c.kind == "monthly_to_annual_pl"]
    assert len(checks) == 2
    assert all(c.status is CheckStatus.PASS and c.difference == "0" for c in checks)
    salaries = [r for r in assessment.records if r.account_code == "641000"]
    assert [r.amount for r in salaries] == ["-40", "-60", "-100"]  # never sign-flipped


def test_stated_total_tie_out_excludes_totals_from_sums() -> None:
    rows = [*BALANCED, [None, "Total", 1500, 1400, "total"]]
    assessment = _assess(_tb(rows))
    assert _check(assessment, "tb_debit_credit").status is CheckStatus.PASS
    stated = [c for c in assessment.checks if c.kind == "stated_total"]
    by_side = {c.check_id: c for c in stated}
    assert by_side["stated_total:TB:debit:2024-12"].status is CheckStatus.PASS
    credit = by_side["stated_total:TB:credit:2024-12"]
    assert credit.difference == "100"  # detail 1500 vs stated 1400
    assert credit.status is CheckStatus.FAIL


def test_missing_currency_and_scale_are_exceptions_no_defaults() -> None:
    parsed = parse_workbook(_tb(BALANCED, meta=["period=2024-12"]), "tb.xlsx")
    assert parsed.records == []
    assert {e.kind for e in parsed.exceptions} == {"missing_currency", "missing_scale"}
    assert reconcile_workbooks([parsed]).reliability is Reliability.LOW


def test_declared_scale_applied_and_scale_mismatch_flagged() -> None:
    scaled = _tb(BALANCED, meta=["currency=EUR", "scale=1000", "period=2024-12"])
    parsed = parse_workbook(scaled, "a.xlsx")
    assert parsed.records[0].amount == "1000000"  # 1000 stated x scale 1000
    assert parsed.records[0].scale == 1000
    other = parse_workbook(_tb(BALANCED), "b.xlsx")
    assessment = reconcile_workbooks([parsed, other])
    assert any(e.kind == "scale_mismatch" for e in assessment.exceptions)
    assert assessment.reliability is Reliability.LOW


def test_negative_debit_sign_ambiguity() -> None:
    rows = [["512000", "Banque", -1000, None, "detail"], *BALANCED[1:]]
    parsed = parse_workbook(_tb(rows), "tb.xlsx")
    assert any(e.kind == "sign_ambiguity" for e in parsed.exceptions)
    assert all(r.account_code != "512000" for r in parsed.records)
    assert reconcile_workbooks([parsed]).reliability is Reliability.LOW


def test_missing_month_is_failed_check_and_open_evidence() -> None:
    content = _monthly("PL", [["701000", "Ventes", 100, 300]], ["2024-01", "2024-03"])
    assessment = _assess(content, expected_periods=["2024-01", "2024-02", "2024-03"])
    assert assessment.missing_periods == ["2024-02"]
    check = _check(assessment, "missing_period")
    assert check.status is CheckStatus.FAIL
    assert assessment.reliability is Reliability.LOW
    assert any("2024-02" in reason for reason in assessment.conditional_reasons)


def test_duplicate_row_and_duplicate_workbook_hash() -> None:
    parsed = parse_workbook(_tb([*BALANCED, BALANCED[0]]), "tb.xlsx")
    assert any(e.kind == "duplicate_row" for e in parsed.exceptions)
    assert len([r for r in parsed.records if r.account_code == "512000"]) == 1
    # Reuse identical bytes: regenerating via openpyxl embeds zip timestamps,
    # so two generations can hash differently and flake this assertion.
    content = _tb(BALANCED)
    same = parse_workbook(content, "copy.xlsx")
    assessment = reconcile_workbooks([parse_workbook(content, "tb.xlsx"), same])
    assert any(e.kind == "duplicate_workbook" for e in assessment.exceptions)
    assert assessment.record_count == 4  # second copy excluded
    assert assessment.reliability is Reliability.LOW


def test_unmapped_review_queue_ordered_by_absolute_amount() -> None:
    rows = [
        *BALANCED,
        ["899000", "Mystere petit", 500, None, "detail"],
        ["898000", "Mystere grand", None, 5000, "detail"],
        ["897000", "Mystere moyen", 2000, None, "detail"],
    ]
    assessment = _assess(_tb(rows))
    assert [m.source_account_code for m in assessment.review_queue] == [
        "898000",
        "897000",
        "899000",
    ]
    assert all(m.status is MappingStatus.UNMAPPED for m in assessment.review_queue)


def test_mapping_confidence_tiers_and_canonical_validation() -> None:
    parsed = parse_workbook(_tb(BALANCED), "tb.xlsx")
    mapping = map_record(parsed.records[0])
    assert (mapping.confidence, mapping.rule_id, mapping.canonical) == (
        1.0,
        "pcg:512",
        "CashAndCashEquivalents",
    )
    label_only = _monthly("BS", [[None, "Trade receivables", 10]], ["2024-12"])
    record = parse_workbook(label_only, "bs.xlsx").records[0]
    assert map_record(record).confidence == 0.9
    prefixed = _monthly("BS", [[None, "Trade receivables EU", 10]], ["2024-12"])
    record = parse_workbook(prefixed, "bs.xlsx").records[0]
    assert map_record(record).confidence == 0.8
    with pytest.raises(ValidationError):
        AccountMapping(
            record_id="x",
            source_account_label="x",
            canonical="NotARealCanonical",
            category="assets",
            status=MappingStatus.MAPPED,
        )


def test_tolerance_inside_and_outside() -> None:
    inside = _tb(
        [
            ["512000", "Banque", 10000, None, "detail"],
            ["101000", "Capital", None, 9995, "detail"],  # diff 5 <= max(1, 10)
        ]
    )
    check = _check(_assess(inside), "tb_debit_credit")
    assert check.tolerance_abs == "10.000" and check.status is CheckStatus.PASS
    outside = _tb(
        [
            ["512000", "Banque", 10000, None, "detail"],
            ["101000", "Capital", None, 9950, "detail"],  # diff 50 > 10
        ]
    )
    check = _check(_assess(outside), "tb_debit_credit")
    assert check.difference == "50" and check.status is CheckStatus.FAIL
    # Explicit tolerance parameters are honoured and recorded.
    parsed = parse_workbook(outside, "tb.xlsx")
    checks, _ = run_tieouts(
        parsed.records, [], tolerance_abs=Decimal(100), tolerance_rel=Decimal(0)
    )
    assert checks[0].status is CheckStatus.PASS and checks[0].tolerance_abs == "100"


def test_formula_without_cached_value_is_exception() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "TB"
    ws.append(["currency=EUR", "scale=1", "period=2024-12"])
    ws.append(["account_code", "account_label", "debit", "credit"])
    ws.append(["512000", "Banque", "=500+500", None])
    ws.append(["101000", "Capital", None, 1000])
    parsed = parse_workbook(_bytes(wb), "tb.xlsx")
    assert any(e.kind == "formula_without_cached_value" for e in parsed.exceptions)
    assert [r.account_code for r in parsed.records] == ["101000"]


def test_strict_string_amounts_and_ambiguous_rejected() -> None:
    rows = [
        ["512000", "Banque", "1 234,56", None, "detail"],
        ["101000", "Capital", None, "1234.56", "detail"],
    ]
    parsed = parse_workbook(_tb(rows), "tb.xlsx")
    assert parsed.exceptions == []
    assert parsed.records[0].amount == "1234.56"
    ambiguous = _tb([["512000", "Banque", "1.234", None, "detail"]])
    parsed = parse_workbook(ambiguous, "tb.xlsx")
    assert any(e.kind == "ambiguous_number" for e in parsed.exceptions)
    assert parsed.records == []


def test_reliability_partial_and_low_coverage_cases() -> None:
    # 9 mapped + 1 tiny unmapped: coverage 0.90 -> partial, not low/high.
    rows = [[f"51200{i}", "Banque", 100, None, "detail"] for i in range(9)] + [
        ["101000", "Capital", None, 900, "detail"],
        ["899000", "Mystere", 1, None, "detail"],
        ["401000", "Fournisseurs", None, 1, "detail"],
    ]
    # 11 mapped of 12 detail = 0.917 coverage
    assessment = _assess(_tb(rows))
    assert assessment.reliability is Reliability.PARTIAL
    assert assessment.conditional is False
    # Coverage below 0.80 -> low even when the TB balances.
    rows = [
        ["512000", "Banque", 100, None, "detail"],
        ["899000", "Mystere", 100, None, "detail"],
        ["898000", "Mystere 2", None, 200, "detail"],
    ]
    assessment = _assess(_tb(rows))
    assert assessment.coverage < 0.80
    assert assessment.reliability is Reliability.LOW
    # Zero records -> low, never high.
    assert _assess(_tb([])).reliability is Reliability.LOW


def test_assessment_json_round_trip() -> None:
    assessment = _assess(_tb(BALANCED))
    restored = ReconciliationAssessment.model_validate_json(assessment.model_dump_json())
    assert restored == assessment
    assert restored.version == "recon-v1"


def _adjusted() -> dict[str, Any]:
    return AdjustedFinancials(
        deal_id="01J0DEAL000000000000000001",
        run_id="01J0RUN0000000000000000001",
        reported=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001", period="FY2024", ebitda=1000.0
        ),
        adjustments=[
            AdjustmentLine(
                ulid="01J0ADJ0000000000000000001",
                deal_id="01J0DEAL000000000000000001",
                line_item_ulid="01J0LI00000000000000000001",
                delta_amount=-100.0,
                rationale="one-off",
                confidence=0.9,
                rule_id="R-1",
                rule_version="2026.1",
                agent_name="expense",
                source_refs=["01J0LI00000000000000000001"],
            )
        ],
        adjusted=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001", period="FY2024", ebitda=900.0
        ),
        confidence=0.85,
    ).model_dump(mode="json")


GRAPH = {
    "nodes": [
        {
            "ulid": "01J0LI00000000000000000001",
            "label": "LineItem",
            "source_document_ulid": DOC,
            "page": 3,
        },
        {"ulid": DOC, "label": "SourceDocument"},
    ],
    "edges": [],
}


def _execute(reconciliation: Any = None) -> Any:
    return execute_diligence(
        request_snapshot={},
        deal_id="01J0DEAL000000000000000001",
        run_id="01J0RUN0000000000000000001",
        adjusted_financials=_adjusted(),
        graph_slice=GRAPH,
        reconciliation=reconciliation,
    )


def test_legacy_execute_diligence_unchanged_without_reconciliation() -> None:
    result = _execute()
    assert result.reconciliation_assessment is None  # not assessed, never high
    assert result.conclusion_status is ConclusionStatus.SUPPORTED
    assert result.ingestion_assessment is not None
    assert "reconciliation_reliability" not in result.ingestion_assessment
    assert all(f.category != "reconciliation" for f in result.findings)


def test_low_reliability_caps_conclusion_and_names_evidence() -> None:
    rows = [row[:] for row in BALANCED]
    rows[0][2] = 1250
    assessment = _assess(_tb(rows), expected_periods=["2024-11", "2024-12"])
    assert assessment.reliability is Reliability.LOW
    result = _execute(assessment)
    assert result.conclusion_status is ConclusionStatus.PARTIAL  # capped from supported
    assert result.reconciliation_assessment is not None
    assert result.reconciliation_assessment.conditional is True
    assert result.ingestion_assessment is not None
    assert result.ingestion_assessment["reconciliation_reliability"] == "low"
    stages = {s.workstream: s for s in result.stages}
    assert stages[WorkstreamId.DATA_ROOM].status is StageStatus.PARTIAL
    recon_findings = [f for f in result.findings if f.category == "reconciliation"]
    assert len(recon_findings) == 1
    finding = recon_findings[0]
    assert finding.amount == 250.0 and finding.currency == "EUR"
    assert finding.source_refs and finding.source_refs[0].sheet == "TB"
    assert finding.source_refs[0].cell_range
    titles = [item.title for item in result.open_items]
    assert any("do not tie out" in title for title in titles)
    assert any("2024-11" in (item.title + (item.why_it_matters or "")) for item in result.open_items)
    assert any("conditional" in title for title in titles)


def test_zero_record_reconciliation_blocks_data_room() -> None:
    assessment = _assess(_tb([]))
    result = _execute(assessment.model_dump(mode="json"))  # dict form accepted
    stages = {s.workstream: s for s in result.stages}
    assert stages[WorkstreamId.DATA_ROOM].status is StageStatus.BLOCKED


def test_ingestion_extractor_xlsx_branch_and_unsupported() -> None:
    result = extract(_tb(BALANCED), "tb.xlsx")
    payload = result.to_dict()
    assert payload["reconciliation"]["records"]
    assert payload["reconciliation"]["exceptions"] == []
    assert result.confidence == 0.9 and result.via == "fany_diligence_xlsx"
    unknown = extract(_tb(BALANCED, meta=[]), "tb.xlsx")
    assert unknown.confidence == 0.0  # review-worthy, not fake success
    assert unknown.to_dict()["reconciliation"]["exceptions"]
    for name in ("old.xls", "macro.xlsm"):
        rejected = extract(b"junk", name)
        assert rejected.confidence == 0.0
        exceptions = rejected.to_dict()["reconciliation"]["exceptions"]
        assert exceptions[0]["kind"] == "unsupported_format"


def test_entity_metadata_stamped_and_absent_is_none_f4() -> None:
    declared = parse_workbook(
        _tb(BALANCED, meta=["currency=EUR", "scale=1", "period=2024-12", "entity=HoldCo SAS"]),
        "tb.xlsx",
        document_id=DOC,
    )
    assert declared.entity == "HoldCo SAS"
    assert {r.entity for r in declared.records} == {"HoldCo SAS"}
    undeclared = parse_workbook(_tb(BALANCED), "tb.xlsx", document_id=DOC)
    assert undeclared.entity is None
    assert {r.entity for r in undeclared.records} == {None}
    conflict = parse_workbook(
        _tb(
            BALANCED,
            meta=["currency=EUR", "scale=1", "period=2024-12", "entity=A", "entity=B"],
        ),
        "tb.xlsx",
    )
    assert any(e.kind == "ambiguous_metadata" for e in conflict.exceptions)
    assert conflict.records == []


def test_multi_entity_tieouts_split_by_entity_f4() -> None:
    """One entity's surplus must not mask another's deficit (combined = 0)."""
    surplus = [
        ["512000", "Banque", 1100, None, "detail"],
        ["101000", "Capital", None, 1000, "detail"],
    ]  # debit-credit = +100
    deficit = [
        ["512000", "Banque", 900, None, "detail"],
        ["101000", "Capital", None, 1000, "detail"],
    ]  # debit-credit = -100; combined would falsely balance
    meta_a = ["currency=EUR", "scale=1", "period=2024-12", "entity=EntityA"]
    meta_b = ["currency=EUR", "scale=1", "period=2024-12", "entity=EntityB"]
    assessment = reconcile_workbooks(
        [
            parse_workbook(_tb(surplus, meta=meta_a), "a.xlsx", document_id="doc-a"),
            parse_workbook(_tb(deficit, meta=meta_b), "b.xlsx", document_id="doc-b"),
        ]
    )
    tb_checks = [c for c in assessment.checks if c.kind == "tb_debit_credit"]
    assert {c.check_id for c in tb_checks} == {
        "tb_debit_credit:entity:EntityA:2024-12",
        "tb_debit_credit:entity:EntityB:2024-12",
    }
    assert all(c.status is CheckStatus.FAIL for c in tb_checks)
    assert {r.entity for r in assessment.records} == {"EntityA", "EntityB"}
    # Single-entity check ids stay exactly as pre-F4.
    single = _assess(_tb(BALANCED, meta=meta_a))
    assert _check(single, "tb_debit_credit").check_id == "tb_debit_credit:2024-12"


def test_legacy_record_payload_without_entity_validates_f4() -> None:
    from fany_config.reconciliation import NormalizedRecord

    record = parse_workbook(_tb(BALANCED), "tb.xlsx").records[0]
    payload = record.model_dump(mode="json")
    payload.pop("entity")
    assert NormalizedRecord.model_validate(payload).entity is None
