"""DD Milestone 10: commercial DD workstream."""

from __future__ import annotations

from datetime import date

import pytest
from fany_agents.diligence import execute_diligence
from fany_agents.diligence.commercial_dd import build_external_query
from fany_config.diligence import (
    CommercialInputs,
    CustomerEvidence,
    MarketClaim,
    StageStatus,
    WorkstreamId,
)
from pydantic import ValidationError

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
ADJUSTED = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0, "revenue": 1000.0},
    "adjustments": [],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0, "revenue": 1000.0},
    "flags": [],
    "confidence": 0.9,
}
REF = {"kind": "document", "document_id": "doc-1", "page": 5, "label": "plan"}
FULL = {
    "code_name": "Project Falcon",
    "target_revenue": 1000.0,
    "target_revenue_currency": "EUR",
    "target_revenue_period": "FY2024",
    "plan_drivers": [
        {
            "name": "price growth",
            "metric": "revenue",
            "management_assumption": 105.0,
            "historical_actual": 100.0,
            "unit": "EURm",
            "period": "FY2025",
            "evidence_refs": [REF],
        },
        {
            "name": "churn improvement",
            "management_assumption": 2.0,
            "historical_actual": 5.0,
            "unit": "%",
            "evidence_refs": [],
        },
    ],
    "market_claims": [
        {
            "claim": "Addressable market grows",
            "value": 5000.0,
            "currency": "EUR",
            "geography": "France",
            "definition": "SMB software spend",
            "grade": "S2",
            "source_title": "Industry report",
            "source_url": "https://example.org/report",
            "publisher": "Example Institute",
            "published_on": "2026-01-15",
            "retrieved_on": "2026-12-20",
        }
    ],
    "customer_evidence": [
        {
            "anonymized_id": "CUST-001",
            "segment": "mid-market",
            "sample_method": "stratified by revenue band",
            "evidence_date": "2026-12-01",
            "coded_summary": "renewal intent positive",
            "supplied_by": "user",
        }
    ],
    "bottom_up_segments": [
        {
            "name": "SMB",
            "accounts": 10000,
            "penetration": 0.1,
            "annual_price": 1200,
            "currency": "EUR",
            "source_label": "management plan p.5",
        }
    ],
}


def _run(commercial: dict | None, workstreams: list[str] | None = None):
    return execute_diligence(
        request_snapshot={
            "workflow": "full_dd",
            "workstreams": workstreams or ["commercial_dd"],
            "commercial_inputs": commercial,
        },
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=ADJUSTED,
        graph_slice={"nodes": [], "edges": []},
    )


def test_no_provider_no_evidence_blocked_with_request_list() -> None:
    result = _run(None)
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.COMMERCIAL_DD)
    assert stage.status is StageStatus.BLOCKED
    case = result.commercial_case
    assert case is not None and case.status == "blocked"
    assert case.research_performed is False
    assert case.drivers == [] and case.market_claims == []
    titles = " ".join(o.title for o in result.open_items)
    assert "plan drivers" in titles and "customer" in titles and "code name" in titles


def test_driver_statuses_bottom_up_and_market_separate_from_revenue() -> None:
    result = _run(FULL)
    case = result.commercial_case
    assert case is not None
    by_name = {d.driver.name: d for d in case.drivers}
    assert by_name["price growth"].status.value == "supported"
    assert by_name["price growth"].backtest_variance_pct == pytest.approx(0.05)
    assert by_name["churn improvement"].status.value == "unsupported"
    assert case.bottom_up_total == pytest.approx(10000 * 0.1 * 1200)
    assert case.target_revenue == 1000.0  # separate field, never conflated
    assert case.flows_to_fdd_lbo is False  # unreviewed
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.COMMERCIAL_DD)
    assert stage.status is StageStatus.PARTIAL  # unsupported driver remains


def test_reviewed_case_flows_and_unreviewed_excluded_from_lbo() -> None:
    reviewed = {**FULL, "reviewed": True, "reviewer": "partner-1"}
    result = _run(reviewed, workstreams=["commercial_dd", "lbo_review"])
    assert result.commercial_case is not None
    assert result.commercial_case.flows_to_fdd_lbo is True

    unreviewed = _run(FULL, workstreams=["commercial_dd", "lbo_review"])
    assert unreviewed.model_assessment is not None
    assert any(
        "commercial case not reviewed" in r for r in unreviewed.model_assessment.conditional_reasons
    )


def test_external_query_code_name_only() -> None:
    payload = build_external_query(
        code_name="Project Falcon", topic="SMB software market size", geography="France"
    )
    assert payload == {
        "code_name": "Project Falcon",
        "topic": "SMB software market size",
        "geography": "France",
        "confidentiality": "code_name_only",
    }
    assert not any(k in payload for k in ("target", "deal_id", "company", "data_room"))
    with pytest.raises(ValueError):
        build_external_query(code_name="a@b.example", topic="x", geography="FR")


def test_contract_validation() -> None:
    with pytest.raises(ValidationError):  # retrieved before published
        MarketClaim.model_validate({**FULL["market_claims"][0], "retrieved_on": "2025-01-01"})
    with pytest.raises(ValidationError):  # identity, not anonymized
        CustomerEvidence.model_validate(
            {**FULL["customer_evidence"][0], "anonymized_id": "john@acme.example"}
        )
    with pytest.raises(ValidationError):  # workflow-logged needs audit ref
        CustomerEvidence.model_validate(
            {**FULL["customer_evidence"][0], "supplied_by": "workflow_logged"}
        )
    with pytest.raises(ValidationError):  # research claim needs audit ref
        CommercialInputs.model_validate({"research_performed": True})
    assert date(2026, 1, 15)  # fixture dates are explicit, not relative
