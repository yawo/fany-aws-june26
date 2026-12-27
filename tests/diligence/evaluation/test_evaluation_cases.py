"""DD §13 evaluation cases over SYNTHETIC fixtures (anonymized, invented).

Covers: missing documents, conflicting statements, multi-entity data,
seasonality, commercial plan gaps, SPA price mechanics; factuality of
headline claims against source refs (uncited withheld); blocked/not-assessed
and successful outcomes for every implemented workstream; determinism;
replay/version diff distinguishing document-set changes from reviewer
edits; and the documented Wirecard baseline (real-PDF ``make demo-real``
is not hermetic and is NOT run here — see the Wirecard test docstring).

Synthetic results prove deterministic behaviour over known inputs only;
they are not evidence of real-world extraction accuracy.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

from fany_agents.diligence import execute_diligence
from fany_agents.diligence.commercial_dd import build_commercial_case
from fany_agents.diligence.review import apply_finding_review
from fany_config import diff_analyses
from fany_config.adjusted_financials import AdjustedFinancials
from fany_config.diligence import CommercialInputs, FindingStatus, StageStatus, WorkstreamId
from fany_config.reconciliation import CheckStatus, Reliability
from fany_diligence import parse_workbook, reconcile_workbooks
from fany_ingestion.classifier import Classification
from fany_ingestion.events import NullEventPublisher
from fany_ingestion.extractor import ExtractionResult, TextBlock
from fany_ingestion.models import Base
from fany_ingestion.registry import DocumentRegistry
from fany_ingestion.storage import InMemoryStorage
from fany_output.diligence_section import build_diligence_section
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from tests.diligence.evaluation import synthetic_fixtures as fx

REPO = Path(__file__).resolve().parents[3]


def _registry() -> DocumentRegistry:
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return DocumentRegistry(
        engine=engine,
        storage=InMemoryStorage(),
        encryption_key="synthetic-eval-key-not-a-secret",
        events=NullEventPublisher(),
    )


def _execute(request: dict[str, Any], **kw: Any) -> Any:
    return execute_diligence(
        request_snapshot=copy.deepcopy(request),
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=copy.deepcopy(fx.ADJUSTED),
        graph_slice=copy.deepcopy(fx.GRAPH),
        **kw,
    )


def _stage(result: Any, workstream: WorkstreamId) -> Any:
    return next(s for s in result.stages if s.workstream is workstream)


# ------------------------------------------------------------ missing docs
def test_missing_documents_readiness_open_request_and_blocked_stage() -> None:
    registry = _registry()
    deal = registry.create_deal("synthetic-client")
    registry.set_checklist(deal.ulid, ["annual_report", "audit_opinion", "interim"])
    registry.patch_checklist(deal.ulid, "audit_opinion", "requested")
    doc, created = registry.ingest(
        filename="synthetic_annual_report.pdf",
        content=b"SYNTHETIC annual report FY2024",
        mime="application/pdf",
        client_id="synthetic-client",
        deal_id=deal.ulid,
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=ExtractionResult(
            text_blocks=[TextBlock(text="SYNTHETIC", page=7)], pages=1
        ),
    )
    assert created
    registry.patch_metadata(doc.ulid, {"reporting_period": "FY2024"}, actor="analyst-1")

    report = registry.readiness(deal.ulid, periods=["FY2024"])
    assert report["readiness"] == "blocked"
    groups = {g["group"]: g["status"] for g in report["groups"]}
    assert groups == {"annual_report": "present", "audit_opinion": "missing", "interim": "missing"}
    missing_audit = [
        item for item in report["open_items"] if item["title"] == "Missing audit_opinion document"
    ]
    assert len(missing_audit) == 1
    assert missing_audit[0]["status"] == "requested"  # open request, not invented
    # Checklist received != extracted/reconciled: lifecycle stays distinct.
    assert report["lifecycle_counts"]["extracted"] == 1
    assert report["counts"]["reconciled"] == 0

    # No documents at all -> data_room and financial_dd blocked, no findings.
    result = execute_diligence(
        request_snapshot={"workflow": "financial_dd", "context": fx.CONTEXT},
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=None,
        graph_slice={"nodes": [], "edges": []},
    )
    assert _stage(result, WorkstreamId.DATA_ROOM).status is StageStatus.BLOCKED
    assert _stage(result, WorkstreamId.FINANCIAL_DD).status is StageStatus.BLOCKED
    assert result.findings == []
    assert result.conclusion_status.value == "not_assessed"


# ------------------------------------------------------- conflicting statements
def test_conflicting_statements_monthly_vs_annual_and_stated_total() -> None:
    # Monthly revenue sums to the synthetic seasonal total 2000, but the
    # stated annual column claims 2600: a conflicting statement, difference
    # hand-calculated as 2000 - 2600 = -600.
    content = fx.synthetic_monthly_pl_bytes(
        months=fx.SEASONAL_MONTHS, revenue=fx.SEASONAL_REVENUE, annual=2600
    )
    assessment = reconcile_workbooks(
        [parse_workbook(content, "synthetic_pl.xlsx", document_id=fx.DOC_SCHEDULE)]
    )
    check = next(c for c in assessment.checks if c.kind == "monthly_to_annual_pl")
    assert check.status is CheckStatus.FAIL
    assert check.difference == "-600"
    assert assessment.reliability is Reliability.LOW
    assert assessment.conditional is True
    assert any("monthly_to_annual_pl" in r for r in assessment.conditional_reasons)
    # Records are never silently altered to force agreement.
    annual = [r for r in assessment.records if r.period_kind == "annual"]
    assert annual and annual[0].amount == "2600"


# --------------------------------------------------------------- multi-entity
def test_multi_entity_inventory_and_per_document_reconciliation() -> None:
    registry = _registry()
    deal = registry.create_deal("synthetic-client")
    docs = {}
    for entity, rows in (("Synthetic HoldCo", fx.TB_BALANCED), ("Synthetic SubCo", fx.TB_ENTITY_B)):
        doc, _ = registry.ingest(
            filename=f"synthetic_tb_{entity.split()[-1].lower()}.xlsx",
            content=fx.synthetic_tb_bytes(rows),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            client_id="synthetic-client",
            deal_id=deal.ulid,
            classification=Classification("interim", 0.9, "rule"),
            extraction=ExtractionResult(pages=1),
        )
        registry.patch_metadata(
            doc.ulid,
            {"entity_name": entity, "perimeter": "synthetic-group", "reporting_period": "FY2024"},
            actor="analyst-1",
        )
        docs[entity] = registry.get_document(doc.ulid)
    assert docs["Synthetic HoldCo"].entity_name == "Synthetic HoldCo"
    assert docs["Synthetic SubCo"].entity_name == "Synthetic SubCo"
    assert docs["Synthetic HoldCo"].ulid != docs["Synthetic SubCo"].ulid

    # Each entity's workbook reconciles on its own document identity.
    for entity, rows, doc_id in (
        ("Synthetic HoldCo", fx.TB_BALANCED, fx.DOC_SCHEDULE),
        ("Synthetic SubCo", fx.TB_ENTITY_B, fx.DOC_ENTITY_B),
    ):
        assessment = reconcile_workbooks(
            [parse_workbook(fx.synthetic_tb_bytes(rows), "synthetic_tb.xlsx", document_id=doc_id)],
            expected_periods=["2024-12"],
        )
        assert assessment.reliability is Reliability.HIGH, entity
        assert {r.document_id for r in assessment.records} == {doc_id}
    # F4: records carry the declared entity and a combined tie-out splits
    # by entity (per-entity check ids), so entities stay distinguishable
    # in one assessment. Undeclared workbooks keep entity=None.
    combined = reconcile_workbooks(
        [
            parse_workbook(
                fx.synthetic_tb_bytes(fx.TB_BALANCED, entity="Synthetic HoldCo"),
                "a.xlsx",
                document_id=fx.DOC_SCHEDULE,
            ),
            parse_workbook(
                fx.synthetic_tb_bytes(fx.TB_ENTITY_B, entity="Synthetic SubCo"),
                "b.xlsx",
                document_id=fx.DOC_ENTITY_B,
            ),
        ]
    )
    assert {r.document_id for r in combined.records} == {fx.DOC_SCHEDULE, fx.DOC_ENTITY_B}
    assert {r.entity for r in combined.records} == {"Synthetic HoldCo", "Synthetic SubCo"}
    tb_ids = {c.check_id for c in combined.checks if c.kind == "tb_debit_credit"}
    assert tb_ids == {
        "tb_debit_credit:entity:Synthetic HoldCo:2024-12",
        "tb_debit_credit:entity:Synthetic SubCo:2024-12",
    }


# ---------------------------------------------------------------- seasonality
def test_seasonality_peak_month_ties_and_missing_peak_fails() -> None:
    full = fx.synthetic_monthly_pl_bytes(
        months=fx.SEASONAL_MONTHS, revenue=fx.SEASONAL_REVENUE, annual=fx.SEASONAL_ANNUAL
    )
    assessment = reconcile_workbooks(
        [parse_workbook(full, "synthetic_pl.xlsx", document_id=fx.DOC_SCHEDULE)],
        expected_periods=fx.SEASONAL_MONTHS,
    )
    check = next(c for c in assessment.checks if c.kind == "monthly_to_annual_pl")
    assert check.status is CheckStatus.PASS and check.difference == "0"
    december = [r for r in assessment.records if r.period == "2024-12"]
    assert december and december[0].amount == "550"  # seasonal peak preserved

    # Dropping the December peak: missing period + annual no longer ties
    # (1450 vs stated 2000, difference -550).
    truncated = fx.synthetic_monthly_pl_bytes(
        months=fx.SEASONAL_MONTHS[:-1],
        revenue=fx.SEASONAL_REVENUE[:-1],
        annual=fx.SEASONAL_ANNUAL,
    )
    assessment = reconcile_workbooks(
        [parse_workbook(truncated, "synthetic_pl.xlsx", document_id=fx.DOC_SCHEDULE)],
        expected_periods=fx.SEASONAL_MONTHS,
    )
    assert assessment.missing_periods == ["2024-12"]
    check = next(c for c in assessment.checks if c.kind == "monthly_to_annual_pl")
    assert check.status is CheckStatus.FAIL and check.difference == "-550"
    assert assessment.reliability is Reliability.LOW


# --------------------------------------------------------- commercial plan gaps
def test_commercial_plan_gaps_unsupported_stale_and_unreviewed() -> None:
    result = _execute(
        {
            "workflow": "full_dd",
            "workstreams": ["commercial_dd", "lbo_review"],
            "context": fx.CONTEXT,
            "commercial_inputs": fx.COMMERCIAL_CONFLICTING,
            "model_inputs": fx.MODEL_FULL,
        }
    )
    case = result.commercial_case
    assert case is not None and case.status == "partial"
    driver = case.drivers[0]
    assert driver.status.value == "unsupported"
    assert driver.backtest_variance_pct == 0.6  # (160-100)/100, hand-calculated
    assert case.stale_claim_ids  # 2020 claim is stale at evaluation date
    assert case.flows_to_fdd_lbo is False  # unreviewed never flows downstream
    titles = " ".join(item.title.lower() for item in result.open_items)
    assert "older than 3 years" in titles
    assert "not reviewed" in titles
    assert result.model_assessment is not None
    assert any(
        "commercial case not reviewed" in r for r in result.model_assessment.conditional_reasons
    )

    # Gap with no evidence at all for a driver: unsupported, never supported.
    inputs = CommercialInputs.model_validate(
        {
            "code_name": "Project Synthetic",
            "plan_drivers": [{"name": "synergy", "management_assumption": 10.0}],
        }
    )
    case, stage, _, open_items = build_commercial_case(
        inputs=inputs, run_id=fx.RUN, today=date(2026, 12, 27)
    )
    assert stage is StageStatus.PARTIAL
    assert case.drivers[0].status.value == "unsupported"
    assert open_items


# ------------------------------------------------------------ SPA price mechanics
def test_spa_price_mechanics_routing_double_count_and_label() -> None:
    result = _execute(
        {
            "workflow": "full_dd",
            "workstreams": ["spa_review"],
            "context": fx.CONTEXT,
            "spa_inputs": fx.SPA_FULL,
        }
    )
    assessment = result.spa_assessment
    assert assessment is not None and assessment.level == "document_review"
    assert assessment.label == "Negotiation support for counsel — not legal advice"
    by_finding = {i.finding_id: i for i in assessment.issues}
    price = by_finding["01J0FND0000000000000000001"]
    assert price.routing.value == "price" and price.category == "net_debt"
    assert price.amount == 50_000.0 and price.currency == "EUR" and price.period == "FY2024"
    assert price.seller_position == "excluded from net debt"
    assert by_finding["01J0FND0000000000000000002"].routing.value == "indemnity"
    assert by_finding["01J0FND0000000000000000003"].routing.value == "warranty"
    assert by_finding["01J0FND0000000000000000004"].category == "nwc"
    assert all(i.evidence_refs and i.counsel_question for i in assessment.issues)
    assert all(c.status == "pass" for c in assessment.double_count_checks)

    conflict = _execute(
        {
            "workflow": "full_dd",
            "workstreams": ["spa_review"],
            "context": fx.CONTEXT,
            "spa_inputs": fx.SPA_DOUBLE_COUNT,
        }
    )
    checks = {c.check_id: c.status for c in conflict.spa_assessment.double_count_checks}
    assert checks["net_debt_nwc_shared_adjustments"] == "fail"
    assert _stage(conflict, WorkstreamId.SPA_REVIEW).status is StageStatus.PARTIAL


# ------------------------------------------------- blocked vs success per stream
def test_each_workstream_blocked_and_success_outcomes() -> None:
    success = _execute(fx.FULL_DD_REQUEST, reconciliation=reconcile_workbooks([
        parse_workbook(
            fx.synthetic_tb_bytes(fx.TB_BALANCED), "synthetic_tb.xlsx", document_id=fx.DOC_SCHEDULE
        )
    ], expected_periods=["2024-12"]))
    for ws in WorkstreamId:
        assert _stage(success, ws).status is StageStatus.COMPLETE, ws

    blocked = execute_diligence(
        request_snapshot={
            "workflow": "full_dd",
            "workstreams": ["commercial_dd", "lbo_review", "spa_review"],
            "context": fx.CONTEXT,
        },
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=None,
        graph_slice={"nodes": [], "edges": []},
    )
    expected = {
        WorkstreamId.DATA_ROOM: StageStatus.BLOCKED,
        WorkstreamId.FINANCIAL_DD: StageStatus.BLOCKED,
        WorkstreamId.COMMERCIAL_DD: StageStatus.BLOCKED,
        # LBO without adjusted EBITDA blocks; with EBITDA but no schedules
        # it is partial/not-assessed (asserted in the rubric sample).
        WorkstreamId.LBO_REVIEW: StageStatus.BLOCKED,
        WorkstreamId.SPA_REVIEW: StageStatus.BLOCKED,
    }
    for ws, status in expected.items():
        assert _stage(blocked, ws).status is status, ws
        assert _stage(blocked, ws).reason  # blocked always explains itself
    assert blocked.findings == []
    assert blocked.open_items  # every block requests specific evidence


# ------------------------------------------------------------------ factuality
def test_headline_claims_resolve_to_source_refs_uncited_withheld() -> None:
    result = _execute(fx.FULL_DD_REQUEST)
    # Bridge arithmetic and price impact are deterministic and cited.
    adjustment = next(f for f in result.findings if f.related_adjustment_ulids)
    assert adjustment.amount == -100_000.0
    assert adjustment.price_impact_amount == adjustment.amount * 8.0
    assert adjustment.source_refs[0].document_id == fx.DOC_STATEMENT
    assert adjustment.source_refs[0].page == 7
    # Commercial headline: bottom-up separate from target revenue, graded.
    assert result.commercial_case.bottom_up_total == 1_200_000.0
    assert result.commercial_case.market_claims[0].grade.value == "S2"
    # LBO headline inputs carry schedule provenance; SPA amount = finding.
    net_debt = next(i for i in result.model_assessment.inputs if i.name == "net_debt")
    assert net_debt.value == 250_000.0 and net_debt.source_refs[0].sheet == "TB"
    price_issue = next(i for i in result.spa_assessment.issues if i.routing.value == "price")
    assert price_issue.amount == 50_000.0 and price_issue.evidence_refs

    section = build_diligence_section(result.model_dump(mode="json"))
    for row in section.findings:
        if row.amount is not None:
            assert row.citations, row.title
    assert any("commercial_dd: complete" in s for s in section.workstream_summaries)
    assert any("spa_review: complete" in s for s in section.workstream_summaries)

    # Seed an uncited numeric claim: the report withholds the number.
    payload = result.model_dump(mode="json")
    payload["findings"].append(
        {
            "id": "01J0FND0000000000000000009",
            "deal_id": fx.DEAL,
            "run_id": fx.RUN,
            "title": "SYNTHETIC uncited exposure",
            "amount": 999_999.0,
            "currency": "EUR",
            "status": "proposed",
            "source_refs": [],
        }
    )
    section = build_diligence_section(payload)
    uncited = next(r for r in section.findings if r.title == "SYNTHETIC uncited exposure")
    assert uncited.amount is None
    assert uncited.amount_label == "not assessed (no source citation)"
    assert uncited.eligible_as_conclusion is False


# ----------------------------------------------------------------- determinism
_VOLATILE = {"started_at", "finished_at", "generated_at", "created_at", "updated_at", "reviewed_at"}


def _canonical(payload: Any) -> Any:
    if isinstance(payload, dict):
        return {k: _canonical(v) for k, v in sorted(payload.items()) if k not in _VOLATILE}
    if isinstance(payload, list):
        return [_canonical(v) for v in payload]
    return payload


def test_determinism_same_inputs_same_version_identical_results() -> None:
    recon = reconcile_workbooks(
        [parse_workbook(
            fx.synthetic_tb_bytes(fx.TB_UNBALANCED), "synthetic_tb.xlsx", document_id=fx.DOC_SCHEDULE
        )],
        expected_periods=["2024-12"],
    )
    first = _execute(fx.FULL_DD_REQUEST, reconciliation=recon)
    second = _execute(fx.FULL_DD_REQUEST, reconciliation=recon)
    assert _canonical(first.model_dump(mode="json")) == _canonical(
        second.model_dump(mode="json")
    )
    assert first.workflow_version == second.workflow_version == "dd-0.1"
    assert [str(f.id) for f in first.findings] == [str(f.id) for f in second.findings]
    assert len({str(f.id) for f in first.findings}) == len(first.findings)

    # Commercial staleness is date-relative by design; with the evaluation
    # date pinned (the builder's explicit ``today`` input) it is identical.
    inputs = CommercialInputs.model_validate(copy.deepcopy(fx.COMMERCIAL_CONFLICTING))
    one = build_commercial_case(inputs=inputs, run_id=fx.RUN, today=date(2026, 12, 27))
    two = build_commercial_case(inputs=inputs, run_id=fx.RUN, today=date(2026, 12, 27))
    assert one[0].model_dump(mode="json") == two[0].model_dump(mode="json")
    assert [str(o.id) for o in one[3]] == [str(o.id) for o in two[3]]


# --------------------------------------------------------------- replay / diff
def test_replay_diff_distinguishes_document_changes_from_reviewer_edits() -> None:
    before_adjusted = AdjustedFinancials.model_validate(copy.deepcopy(fx.ADJUSTED))
    before = _execute({"workflow": "financial_dd", "context": fx.CONTEXT})

    # Document-set change: a new supporting schedule lands and produces a
    # second adjustment (-50,000); adjusted EBITDA moves 900,000 -> 850,000.
    after_payload = copy.deepcopy(fx.ADJUSTED)
    after_payload["adjustments"].append(
        {
            "ulid": "01J0ADJ0000000000000000002",
            "deal_id": fx.DEAL,
            "line_item_ulid": fx.LINE_ITEM,
            "delta_amount": -50_000.0,
            "rationale": "SYNTHETIC lease schedule adjustment",
            "confidence": 0.9,
            "rule_id": "SYN-R-2",
            "rule_version": "2026.1",
            "agent_name": "expense",
            "source_refs": [fx.LINE_ITEM],
        }
    )
    after_payload["adjusted"]["ebitda"] = 850_000.0
    after_adjusted = AdjustedFinancials.model_validate(after_payload)
    after = execute_diligence(
        request_snapshot={"workflow": "financial_dd", "context": fx.CONTEXT},
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        adjusted_financials=after_payload,
        graph_slice=copy.deepcopy(fx.GRAPH),
    )
    doc_diff = diff_analyses(
        before_adjusted,
        after_adjusted,
        from_version=1,
        to_version=2,
        before_diligence=before.model_dump(mode="json"),
        after_diligence=after.model_dump(mode="json"),
    )
    assert [a.ulid for a in doc_diff.adjustments_added] == ["01J0ADJ0000000000000000002"]
    assert doc_diff.adjustments_changed == [] and doc_diff.adjustments_removed == []
    ebitda_delta = next(m for m in doc_diff.metric_deltas if m.name == "adjusted_ebitda")
    assert ebitda_delta.delta == -50_000.0
    new_findings = [c for c in doc_diff.diligence_finding_changes if c.from_status is None]
    assert len(new_findings) == 1 and new_findings[0].to_status == "proposed"
    assert new_findings[0].reviewer is None  # document-driven, not a review

    # Reviewer edit only: same documents, same adjusted financials, one
    # finding accepted. The diff shows review movement and nothing else.
    finding = next(f for f in before.findings if f.related_adjustment_ulids)
    reviewed_payload, _, previous, changed = apply_finding_review(
        before.model_dump(mode="json"),
        deal_id=fx.DEAL,
        run_id=fx.RUN,
        finding_id=str(finding.id),
        status=FindingStatus.ACCEPTED,
        reviewer="partner-1",
        reviewer_note="SYNTHETIC schedule checked",
        note_provided=True,
    )
    assert changed and previous == "proposed"
    review_diff = diff_analyses(
        before_adjusted,
        before_adjusted,
        from_version=2,
        to_version=3,
        before_diligence=before.model_dump(mode="json"),
        after_diligence=reviewed_payload,
    )
    assert review_diff.adjustments_added == []
    assert review_diff.adjustments_changed == []
    assert all(m.delta in (0.0, None) for m in review_diff.metric_deltas)
    assert len(review_diff.diligence_finding_changes) == 1
    change = review_diff.diligence_finding_changes[0]
    assert (change.from_status, change.to_status, change.reviewer) == (
        "proposed",
        "accepted",
        "partner-1",
    )


# ------------------------------------------------------------------- Wirecard
def test_wirecard_documented_baseline_constants_exist() -> None:
    """Documented Wirecard baseline is present and internally consistent.

    ``make demo-real`` itself is NOT hermetic (downloads the public PDFs,
    runs Docling/OCR; PDFs are not committed) and is not run by this
    suite. The supported hermetic regression path is the synthetic
    Wirecard e2e suite (``tests/e2e/test_wirecard_synthetic.py`` +
    ``test_red_flags.py``), run separately and recorded in
    ``docs/diligence_evaluation.md``. This test only pins the documented
    real-filing baseline so a silent edit of the published result or the
    manifest fails loudly; it does not re-verify the real PDFs.
    """
    manifest = json.loads((REPO / "data/datasets/wirecard/real_manifest.json").read_text())
    by_year = {d["fiscal_year"]: d for d in manifest["documents"]}
    assert by_year["2017"]["published"]["revenue"] == 1_489_954_000.0
    assert by_year["2017"]["published"]["ebitda"] == 412_613_000.0
    assert by_year["2018"]["published"]["revenue"] == 2_016_200_000.0
    assert by_year["2018"]["published"]["ebitda"] == 560_500_000.0
    assert manifest["prd_red_flags"] == [
        "related_party_concentration",
        "revenue_cashflow_divergence",
        "off_balance_sheet",
        "auditor_language_deviation",
    ]
    result_doc = (REPO / "docs/demo/wirecard_real_result.md").read_text()
    assert "4/4 headline figures match" in result_doc
    assert "1/4 PRD red flags fire" in result_doc
    assert "off_balance_sheet: fired" in result_doc
    # The real PDFs are downloaded on demand, never committed fixtures.
    assert not (REPO / "data/datasets/wirecard/pdfs").exists()
