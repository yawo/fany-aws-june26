"""DD Milestone 3: catalog, planner, stage lifecycle."""

from __future__ import annotations

import pytest
from fany_agents.diligence import execute_diligence, plan_workstreams, validate_catalog
from fany_config.diligence import DiligenceRequest, StageStatus, WorkstreamId
from pydantic import ValidationError

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
GRAPH = {
    "nodes": [
        {"ulid": "01J0DOC0000000000000000001", "label": "SourceDocument"},
        {
            "ulid": "01J0LI0000000000000000REV",
            "label": "LineItem",
            "source_document_ulid": "01J0DOC0000000000000000001",
            "page": 1,
        },
    ],
    "edges": [],
}
ADJUSTED = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "adjustments": [],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "flags": [],
    "confidence": 0.9,
}


def _req(**kw: object) -> DiligenceRequest:
    return DiligenceRequest.model_validate(kw)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (None, []),
        ({}, [WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD]),
        (
            {"workflow": "financial_dd", "workstreams": ["commercial_dd"]},
            [WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD, WorkstreamId.COMMERCIAL_DD],
        ),
        (
            {"workflow": "full_dd", "workstreams": ["spa_review", "lbo_review"]},
            [
                WorkstreamId.DATA_ROOM,
                WorkstreamId.FINANCIAL_DD,
                WorkstreamId.LBO_REVIEW,
                WorkstreamId.SPA_REVIEW,
            ],
        ),
    ],
)
def test_planner_table(payload: dict | None, expected: list[WorkstreamId]) -> None:
    planned = plan_workstreams(_req(**payload) if payload is not None else None)
    assert [p.workstream for p in planned] == expected


def test_planner_rejects_invalid_id() -> None:
    with pytest.raises(ValidationError):
        _req(workstreams=["tax_dd"])


def test_catalog_registers_exactly_five_canonical() -> None:
    validate_catalog()


def test_execute_complete_and_skipped_optional() -> None:
    events: list[tuple[str, str]] = []
    result = execute_diligence(
        request_snapshot={
            "workflow": "full_dd",
            "workstreams": ["commercial_dd", "lbo_review", "spa_review"],
        },
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=ADJUSTED,
        graph_slice=GRAPH,
        progress_sink=lambda run_id, stage, **kw: events.append((run_id, stage)),
    )
    by_ws = {s.workstream: s for s in result.stages}
    assert by_ws[WorkstreamId.DATA_ROOM].status is StageStatus.COMPLETE
    assert by_ws[WorkstreamId.FINANCIAL_DD].status is StageStatus.COMPLETE
    # M11: spa_review enabled; no inputs/findings -> blocked checklist.
    assert by_ws[WorkstreamId.SPA_REVIEW].status is StageStatus.BLOCKED
    assert by_ws[WorkstreamId.SPA_REVIEW].skill_version == "0.1.0"
    assert result.spa_assessment is not None
    assert "spa_or_term_sheet_source_refs" in result.spa_assessment.missing_inputs
    # M10: commercial_dd enabled; no evidence/provider -> blocked + requests.
    assert by_ws[WorkstreamId.COMMERCIAL_DD].status is StageStatus.BLOCKED
    assert result.commercial_case is not None
    assert result.commercial_case.status == "blocked"
    # M9: lbo_review is enabled; without reviewed schedules/hurdle and with
    # reconciliation not assessed it reports partial, never skipped/silent.
    assert by_ws[WorkstreamId.LBO_REVIEW].status is StageStatus.PARTIAL
    assert result.model_assessment is not None
    assert "net_debt" in result.model_assessment.missing_inputs
    assert events and all(stage.startswith("diligence:") for _, stage in events)
    assert result.ingestion_assessment is not None
    assert result.ingestion_assessment["readiness"] == "ready"


def test_execute_blocked_missing_prerequisites_creates_open_items() -> None:
    result = execute_diligence(
        request_snapshot={},
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=None,
        graph_slice={"nodes": [], "edges": []},
    )
    assert all(s.status is StageStatus.BLOCKED for s in result.stages)
    assert len(result.open_items) == 2
    assert result.findings == []  # no invented facts


def test_retry_stable_stage_and_open_item_ids() -> None:
    kwargs = dict(
        request_snapshot={},
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=None,
        graph_slice={"nodes": [], "edges": []},
    )
    first = execute_diligence(**kwargs)  # type: ignore[arg-type]
    second = execute_diligence(**kwargs)  # type: ignore[arg-type]
    assert [s.stage_id for s in first.stages] == [s.stage_id for s in second.stages]
    assert [o.id for o in first.open_items] == [o.id for o in second.open_items]
