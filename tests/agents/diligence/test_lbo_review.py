"""DD Milestone 9: LBO input provenance + reliability gating (agents side)."""

from __future__ import annotations

import pytest
from fany_agents.diligence import execute_diligence
from fany_config.diligence import ModelInputProvenance, StageStatus, WorkstreamId
from fany_config.reconciliation import ReconciliationAssessment
from pydantic import ValidationError

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
GRAPH = {"nodes": [], "edges": []}
ADJUSTED = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 120.0},
    "adjustments": [],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "flags": [],
    "confidence": 0.9,
}
SCHEDULES = [
    {
        "name": name,
        "value": value,
        "currency": "EUR",
        "period": "FY2024",
        "case": "lender",
        "source_kind": "document",
        "finding_id": f"finding-{name}",
        "source_refs": [{"kind": "document", "document_id": "doc-1", "page": 3, "label": name}],
        "support_grade": "B",
    }
    for name, value in (("net_debt", 250.0), ("nwc", 40.0), ("capex", 15.0))
]


def _run(model_inputs: dict | None, recon: dict | None = None, adjusted: dict | None = ADJUSTED):
    return execute_diligence(
        request_snapshot={
            "workflow": "full_dd",
            "workstreams": ["lbo_review"],
            "context": {"currency": "EUR", "periods": ["FY2024"]},
            "model_inputs": model_inputs,
        },
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=adjusted,
        graph_slice=GRAPH,
        reconciliation=ReconciliationAssessment.model_validate(recon) if recon else None,
    )


def _recon(reliability: str) -> dict:
    return {
        "reliability": reliability,
        "conditional": reliability != "high",
        "conditional_reasons": ["seeded"] if reliability != "high" else [],
        "coverage": 1.0,
        "record_count": 4,
        "checks": [],
        "records": [],
        "review_queue": [],
    }


def test_missing_inputs_visible_seller_ebitda_never_used() -> None:
    result = _run(None)
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.PARTIAL
    assessment = result.model_assessment
    assert assessment is not None
    assert set(assessment.missing_inputs) == {
        "net_debt",
        "nwc",
        "capex",
        "entry_multiple",
        "target_irr_hurdle",
    }
    ebitda = next(i for i in assessment.inputs if i.name == "adjusted_ebitda")
    assert ebitda.value == 100.0  # adjusted, not reported/seller 120
    assert assessment.irr is None  # agents never compute IRR
    assert any("net_debt" in item.title for item in result.open_items)


def test_complete_reviewed_inputs_high_reliability() -> None:
    result = _run(
        {
            "case": "lender",
            "currency": "EUR",
            "target_irr_hurdle": 0.2,
            "entry_multiple": 8.0,
            "inputs": SCHEDULES,
        },
        recon=_recon("high"),
    )
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.COMPLETE
    assessment = result.model_assessment
    assert assessment is not None and assessment.missing_inputs == []
    net_debt = next(i for i in assessment.inputs if i.name == "net_debt")
    assert net_debt.case.value == "lender"
    assert net_debt.finding_id == "finding-net_debt"
    assert net_debt.source_refs[0].page == 3


def test_low_reliability_blocks_and_not_assessed_is_conditional() -> None:
    full = {
        "currency": "EUR",
        "target_irr_hurdle": 0.2,
        "entry_multiple": 8.0,
        "inputs": SCHEDULES,
    }
    low = _run(full, recon=_recon("low"))
    stage = next(s for s in low.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.BLOCKED
    assert low.model_assessment is not None
    assert low.model_assessment.reliability_gate == "low"

    unassessed = _run(full)
    stage = next(s for s in unassessed.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.PARTIAL
    assert unassessed.model_assessment is not None
    assert unassessed.model_assessment.conditional is True


def test_broken_sources_uses_and_basis_detected() -> None:
    result = _run(
        {
            "currency": "EUR",
            "target_irr_hurdle": 0.2,
            "entry_multiple": 8.0,
            "sources": {"debt": 400.0, "equity": 300.0},
            "uses": {"purchase": 800.0},
            "inputs": [
                {**SCHEDULES[0], "currency": "USD"},
                SCHEDULES[1],
                SCHEDULES[2],
            ],
        },
        recon=_recon("high"),
    )
    assessment = result.model_assessment
    assert assessment is not None
    checks = {c.check_id: c.status for c in assessment.integrity_checks}
    assert checks["sources_equals_uses"] == "fail"
    assert checks["basis_consistency"] == "fail"
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.BLOCKED


def test_no_adjusted_ebitda_blocks() -> None:
    result = _run({"currency": "EUR"}, adjusted=None)
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.LBO_REVIEW)
    assert stage.status is StageStatus.BLOCKED
    assert result.model_assessment is not None
    assert "adjusted_ebitda" in result.model_assessment.missing_inputs


def test_provenance_contract_rejects_unlabelled_assumption() -> None:
    with pytest.raises(ValidationError):
        ModelInputProvenance(name="growth", value=0.03, source_kind="assumption")
    with pytest.raises(ValidationError):
        ModelInputProvenance(name="net_debt", value=10.0)  # monetary, no currency
    ok = ModelInputProvenance(
        name="growth",
        value=0.03,
        source_kind="assumption",
        assumption_label="sponsor case",
        override_history=[
            {
                "actor": "analyst-1",
                "reason": "IC feedback",
                "previous_value": 0.02,
                "new_value": 0.03,
            }
        ],
    )
    assert ok.override_history[0].actor == "analyst-1"
