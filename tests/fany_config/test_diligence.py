"""DD Milestone 1: shared diligence contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fany_config.diligence import (
    CddSourceGrade,
    DiligenceFinding,
    DiligenceRequest,
    DiligenceResult,
    DiligenceSourceRef,
    FddSupportGrade,
    FindingStatus,
    SourceKind,
    WorkstreamId,
)
from pydantic import ValidationError

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
DOC = "01J0DOC0000000000000000001"


def _doc_ref() -> DiligenceSourceRef:
    return DiligenceSourceRef(kind=SourceKind.DOCUMENT, document_id=DOC, page=3)


def test_request_defaults_and_dedupes_workstreams() -> None:
    req = DiligenceRequest.model_validate(
        {"workstreams": ["financial_dd", "financial_dd", "data_room"]}
    )
    assert req.workflow.value == "financial_dd"
    assert req.workstreams == [WorkstreamId.FINANCIAL_DD, WorkstreamId.DATA_ROOM]
    assert req.context.currency == "EUR"
    assert req.context.deal_multiple is None


def test_request_rejects_unsupported_workstream_and_workflow() -> None:
    with pytest.raises(ValidationError):
        DiligenceRequest.model_validate({"workstreams": ["tax_dd"]})
    with pytest.raises(ValidationError):
        DiligenceRequest.model_validate({"workflow": "vendor_dd"})


def test_document_ref_requires_document_and_location() -> None:
    with pytest.raises(ValidationError):
        DiligenceSourceRef(kind=SourceKind.DOCUMENT, page=1)
    with pytest.raises(ValidationError):
        DiligenceSourceRef(kind=SourceKind.DOCUMENT, document_id=DOC)
    assert _doc_ref().page == 3
    sheet_ref = DiligenceSourceRef(
        kind=SourceKind.DOCUMENT, document_id=DOC, sheet="TB", cell_range="A1:B9"
    )
    assert sheet_ref.sheet == "TB"


def test_external_ref_requires_url_title_and_dates() -> None:
    with pytest.raises(ValidationError):
        DiligenceSourceRef(kind=SourceKind.EXTERNAL, external_url="https://example.com")
    ref = DiligenceSourceRef(
        kind=SourceKind.EXTERNAL,
        external_url="https://example.com/report",
        external_title="Market report",
        publisher="Example",
        published_on="2026-01-01",
        retrieved_on="2026-12-01",
        cdd_grade=CddSourceGrade.S2,
    )
    assert ref.cdd_grade is CddSourceGrade.S2


def test_assumption_is_labelled_and_cannot_masquerade() -> None:
    with pytest.raises(ValidationError):
        DiligenceSourceRef(kind=SourceKind.ASSUMPTION)
    with pytest.raises(ValidationError):
        DiligenceSourceRef(kind=SourceKind.ASSUMPTION, label="growth", document_id=DOC)
    ref = DiligenceSourceRef(kind=SourceKind.ASSUMPTION, label="management growth case")
    assert ref.kind is SourceKind.ASSUMPTION


def test_finding_amount_requires_currency() -> None:
    with pytest.raises(ValidationError):
        DiligenceFinding(deal_id=DEAL, run_id=RUN, title="x", amount=100.0)
    finding = DiligenceFinding(
        deal_id=DEAL, run_id=RUN, title="x", amount=100.0, currency="EUR"
    )
    assert finding.currency == "EUR"
    with pytest.raises(ValidationError):
        DiligenceFinding(
            deal_id=DEAL, run_id=RUN, title="x", amount_low=10, amount_high=5, currency="EUR"
        )


def test_accepted_finding_requires_rationale_and_sources() -> None:
    with pytest.raises(ValidationError):
        DiligenceFinding(
            deal_id=DEAL, run_id=RUN, title="x", status=FindingStatus.ACCEPTED, rationale="ok"
        )
    with pytest.raises(ValidationError):
        DiligenceFinding(
            deal_id=DEAL,
            run_id=RUN,
            title="x",
            status=FindingStatus.ACCEPTED,
            source_refs=[_doc_ref()],
        )
    ok = DiligenceFinding(
        deal_id=DEAL,
        run_id=RUN,
        title="x",
        status=FindingStatus.ACCEPTED,
        rationale="traced to audited accounts",
        source_refs=[_doc_ref()],
        support_grade=FddSupportGrade.A,
        confidence=0.9,
    )
    assert ok.support_grade is FddSupportGrade.A
    assert ok.cdd_grade is None  # grades stay distinct


def test_result_json_round_trip_and_old_payload_readable() -> None:
    result = DiligenceResult(
        selected_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
        findings=[
            DiligenceFinding(
                deal_id=DEAL,
                run_id=RUN,
                title="One-off add-back",
                amount=-50_000.0,
                currency="EUR",
                rationale="restructuring",
                source_refs=[_doc_ref()],
            )
        ],
    )
    payload = json.loads(result.model_dump_json())
    restored = DiligenceResult.model_validate(payload)
    assert restored == result
    assert restored.schema_version == "1.0"
    # Old/minimal payloads lacking new optional fields still validate.
    minimal = DiligenceResult.model_validate({})
    assert minimal.findings == []
    assert minimal.conclusion_status.value == "not_assessed"


def test_contracts_do_not_import_service_packages() -> None:
    source = (
        Path(__file__).resolve().parents[2]
        / "packages/fany-config/src/fany_config/diligence.py"
    ).read_text()
    for forbidden in ("fany_agents", "fany_portal", "fany_models", "fany_output"):
        assert forbidden not in source


def test_reviewer_note_round_trip_and_accepted_rule() -> None:
    """DD M5: reviewer_note additive; accepted needs rationale-or-note + refs."""
    import pytest
    from pydantic import ValidationError

    finding = DiligenceFinding(
        deal_id=DEAL,
        run_id=RUN,
        title="t",
        status="accepted",
        rationale="",
        reviewer_note="reviewer verified against source",
        source_refs=[_doc_ref()],
    )
    restored = DiligenceFinding.model_validate(json.loads(finding.model_dump_json()))
    assert restored.reviewer_note == "reviewer verified against source"
    # Old payload without reviewer_note still validates.
    payload = json.loads(finding.model_dump_json())
    del payload["reviewer_note"]
    payload["status"] = "proposed"
    assert DiligenceFinding.model_validate(payload).reviewer_note is None
    # Accepted with neither rationale nor note, or without refs: rejected.
    with pytest.raises(ValidationError):
        DiligenceFinding(
            deal_id=DEAL, run_id=RUN, title="t", status="accepted", source_refs=[_doc_ref()]
        )
    with pytest.raises(ValidationError):
        DiligenceFinding(
            deal_id=DEAL,
            run_id=RUN,
            title="t",
            status="accepted",
            reviewer_note="note",
            source_refs=[],
        )
