"""DD Milestone 8: report integration.

Legacy reports render unchanged without diligence; a diligence result adds
a labelled section where only accepted findings are conclusions and every
numeric claim carries a citation or is withheld as not assessed.
"""

from __future__ import annotations

import io
from typing import Any

from fany_config import AdjustedFinancials, diff_analyses
from fany_output.contracts import TEMPLATE_VERSION
from fany_output.diligence_section import build_diligence_section
from fany_output.pack_service import HttpDiligenceLoader, OutputPackService
from fany_output.render import PackRenderer
from pypdf import PdfReader

from tests.output.conftest import DEAL, RUN

DOC = "01J0DOC0000000000000000001"


def _diligence_result() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "workflow": "financial_dd",
        "workflow_version": "dd-0.1",
        "selected_workstreams": ["data_room", "financial_dd", "commercial_dd"],
        "context_snapshot": {"currency": "EUR", "periods": ["FY2024"]},
        "stages": [
            {
                "stage_id": "diligence:data_room",
                "workstream": "data_room",
                "status": "partial",
                "reason": "readiness is partial",
                "skill_id": "data-room-ingestion",
                "skill_version": "1",
            },
            {
                "stage_id": "diligence:commercial_dd",
                "workstream": "commercial_dd",
                "status": "skipped",
                "reason": "not_enabled_in_phase",
                "skill_id": "commercial-due-diligence",
                "skill_version": "1",
            },
        ],
        "findings": [
            {
                "id": "01J0FND0000000000000000001",
                "deal_id": DEAL,
                "run_id": RUN,
                "title": "Proposed one-off add-back",
                "category": "adjustment",
                "amount": 250000.0,
                "currency": "EUR",
                "status": "proposed",
                "support_grade": "B",
                "price_destination": "ebitda_adjustment",
                "rationale": "non-recurring per note 14",
                "source_refs": [
                    {
                        "id": "01J0REF0000000000000000001",
                        "kind": "document",
                        "document_id": DOC,
                        "page": 47,
                    }
                ],
            },
            {
                "id": "01J0FND0000000000000000002",
                "deal_id": DEAL,
                "run_id": RUN,
                "title": "Accepted debt-like item",
                "category": "net_debt",
                "amount": 100000.0,
                "currency": "EUR",
                "status": "accepted",
                "price_destination": "net_debt",
                "rationale": "lease liability schedule",
                "reviewer": "partner@example.com",
                "source_refs": [
                    {
                        "id": "01J0REF0000000000000000002",
                        "kind": "document",
                        "document_id": DOC,
                        "sheet": "BS",
                        "cell_range": "B12",
                    }
                ],
            },
            {
                "id": "01J0FND0000000000000000003",
                "deal_id": DEAL,
                "run_id": RUN,
                "title": "Uncited exposure claim",
                "category": "risk",
                "amount": 999999.0,
                "currency": "EUR",
                "status": "proposed",
                "source_refs": [],
            },
        ],
        "open_items": [
            {
                "id": "01J0TEM0000000000000000001",
                "title": "Resolve failed tie-out tb_debit_credit:2024-12",
                "why_it_matters": "unexplained difference",
                "blocking_workstreams": ["data_room", "financial_dd"],
                "status": "open",
            }
        ],
        "conclusion_status": "partial",
        "ingestion_assessment": {"readiness": "partial"},
        "reconciliation_assessment": {
            "version": "recon-v1",
            "reliability": "low",
            "coverage": 1.0,
            "record_count": 4,
            "mapped_count": 4,
            "conditional": True,
            "conditional_reasons": ["tie-out failed: tb_debit_credit:2024-12"],
        },
        "generated_at": "2026-12-26T18:00:00+00:00",
    }


class StubDiligenceLoader:
    def __init__(self, result: dict[str, Any] | None) -> None:
        self._result = result

    def load(self, deal_id: str, run_id: str | None = None) -> dict[str, Any] | None:
        return self._result


def _service(pack_service: OutputPackService, loader: Any) -> OutputPackService:
    return OutputPackService(
        af_loader=pack_service._af,
        models_loader=pack_service._models,
        coverage_loader=pack_service._coverage,
        audit_loader=pack_service._audit,
        diligence_loader=loader,
    )


def _pack_text(ctx: Any) -> str:
    rendered = PackRenderer().render(ctx)
    reader = PdfReader(io.BytesIO(rendered.analysis_pack_pdf))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_legacy_report_unchanged_without_diligence(pack_service: OutputPackService) -> None:
    ctx = pack_service.build_context(DEAL)
    assert ctx.diligence is None
    assert "Due diligence" not in _pack_text(ctx)
    # Loader present but legacy run (no result) also renders unchanged.
    ctx2 = _service(pack_service, StubDiligenceLoader(None)).build_context(DEAL)
    assert ctx2.diligence is None


def test_section_labels_proposed_and_accepted_only_conclusions() -> None:
    section = build_diligence_section(_diligence_result())
    assert section.conclusion_status == "partial"
    assert section.reliability == "low"
    assert section.conditional is True
    assert section.workflow_version == "dd-0.1"
    assert section.as_of is not None and section.as_of.startswith("2026-12-26")
    by_title = {f.title: f for f in section.findings}
    assert by_title["Accepted debt-like item"].eligible_as_conclusion is True
    assert by_title["Proposed one-off add-back"].eligible_as_conclusion is False
    # F2: FDD support grade renders; ungraded legacy findings stay None.
    assert by_title["Proposed one-off add-back"].support_grade == "B"
    assert by_title["Accepted debt-like item"].support_grade is None
    assert section.findings[0].eligible_as_conclusion is True  # conclusions first
    assert section.finding_counts == {"proposed": 2, "accepted": 1}
    stages = {s.workstream: s for s in section.stages}
    assert stages["commercial_dd"].status == "skipped"
    assert stages["commercial_dd"].reason == "not_enabled_in_phase"


def test_uncited_numeric_claim_withheld_and_labelled() -> None:
    section = build_diligence_section(_diligence_result())
    uncited = next(f for f in section.findings if f.title == "Uncited exposure claim")
    assert uncited.amount is None
    assert uncited.amount_label == "not assessed (no source citation)"
    cited = next(f for f in section.findings if f.title == "Accepted debt-like item")
    assert cited.amount == 100000.0
    assert cited.citations and "BS!B12" in cited.citations[0]


def test_pack_renders_diligence_section(pack_service: OutputPackService) -> None:
    ctx = _service(pack_service, StubDiligenceLoader(_diligence_result())).build_context(DEAL)
    assert ctx.diligence is not None
    assert ctx.template_version == TEMPLATE_VERSION == "1.1.0"
    text = _pack_text(ctx)
    assert "Due diligence" in text
    assert "partial" in text
    assert "CONDITIONAL" in text
    assert "accepted: Accepted debt-like item" in text
    assert "proposed: Proposed one-off add-back" in text
    assert "999,999" not in text  # uncited number never rendered
    assert "Resolve failed tie-out" in text
    assert "commercial_dd" in text and "skipped" in text


def test_loader_failure_is_explicit_not_legacy(pack_service: OutputPackService) -> None:
    class Boom:
        def load(self, deal_id: str, run_id: str | None = None) -> None:
            raise RuntimeError("agents unreachable")

    ctx = _service(pack_service, Boom()).build_context(DEAL)
    assert ctx.diligence is not None
    assert ctx.diligence.available is False
    assert "agents unreachable" in (ctx.diligence.unavailable_reason or "")
    assert "unavailable" in _pack_text(ctx)


def test_http_loader_scopes_to_deal_and_run(monkeypatch: Any) -> None:
    runs = {
        "runs": [
            {"deal_id": "other", "run_id": "r0", "diligence_result": {"x": 0}},
            {"deal_id": DEAL, "run_id": "r1", "diligence_result": {"x": 1}},
            {"deal_id": DEAL, "run_id": RUN},  # legacy run, no result
        ]
    }
    monkeypatch.setattr("fany_output.pack_service._http_get_json", lambda url, timeout: runs)
    loader = HttpDiligenceLoader("http://agents:8085")
    assert loader.load(DEAL, RUN) is None  # requested run is legacy
    assert loader.load(DEAL) == {"x": 1}  # latest diligence run for deal
    assert loader.load("missing-deal") is None


def test_version_diff_shows_reviewed_state_movement(
    adjusted_financials: AdjustedFinancials,
) -> None:
    before = _diligence_result()
    after = _diligence_result()
    after["findings"][0]["status"] = "accepted"
    after["findings"][0]["reviewer"] = "partner@example.com"
    after["conclusion_status"] = "supported"
    after["reconciliation_assessment"]["reliability"] = "high"
    diff = diff_analyses(
        adjusted_financials,
        adjusted_financials,
        from_version=1,
        to_version=2,
        before_diligence=before,
        after_diligence=after,
    )
    assert len(diff.diligence_finding_changes) == 1
    change = diff.diligence_finding_changes[0]
    assert change.from_status == "proposed" and change.to_status == "accepted"
    assert change.reviewer == "partner@example.com"
    assert diff.diligence_conclusion_from == "partial"
    assert diff.diligence_conclusion_to == "supported"
    assert diff.diligence_reliability_from == "low"
    assert diff.diligence_reliability_to == "high"
    legacy = diff_analyses(adjusted_financials, adjusted_financials, from_version=1, to_version=2)
    assert legacy.diligence_finding_changes == []
    assert legacy.diligence_conclusion_to is None
