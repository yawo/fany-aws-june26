"""DD Milestone 11: SPA financial mechanics workstream."""

from __future__ import annotations

import pytest
from fany_agents.diligence import execute_diligence
from fany_config.diligence import MarketPracticeClaim, SpaInputs, StageStatus, WorkstreamId
from pydantic import ValidationError

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
ADJUSTED = {
    "deal_id": DEAL,
    "run_id": RUN,
    "reported": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "adjustments": [],
    "adjusted": {"deal_id": DEAL, "period": "FY2024", "ebitda": 100.0},
    "flags": [],
    "confidence": 0.9,
}
REF = {"kind": "document", "document_id": "doc-1", "page": 7, "label": "schedule"}


def _finding(fid: str, **kw: object) -> dict:
    base = {
        "id": fid,
        "deal_id": DEAL,
        "run_id": RUN,
        "title": f"Finding {fid}",
        "amount": 50.0,
        "currency": "EUR",
        "period": "FY2024",
        "confidence": 0.9,
        "status": "accepted",
        "price_destination": "net_debt",
        "rationale": "reviewed",
        "source_refs": [REF],
    }
    base.update(kw)
    return base


FULL = {
    "side": "buy_side",
    "jurisdiction": "France",
    "price_mechanism": "locked_box",
    "client_priorities": ["net debt definition", "leakage"],
    "spa_source_refs": [REF],
    "accepted_findings": [
        _finding("01J0FND0000000000000000001"),
        _finding(
            "01J0FND0000000000000000002",
            title="Uncertain tax exposure",
            category="tax",
            amount=None,
            amount_low=10.0,
            amount_high=90.0,
            confidence=0.5,
            price_destination="monitor",
        ),
        _finding(
            "01J0FND0000000000000000003",
            title="Unknown litigation",
            category="litigation",
            amount=None,
            currency=None,
            period=None,
            price_destination="monitor",
        ),
        _finding(
            "01J0FND0000000000000000004",
            title="Working capital peg",
            price_destination="working_capital",
        ),
    ],
    "positions": [
        {
            "finding_id": "01J0FND0000000000000000001",
            "seller_position": "excluded from net debt",
            "buyer_position": "debt-like item",
            "priority": "high",
        }
    ],
}


def _run(spa: dict | None):
    return execute_diligence(
        request_snapshot={
            "workflow": "full_dd",
            "workstreams": ["spa_review"],
            "spa_inputs": spa,
        },
        deal_id=DEAL,
        run_id=RUN,
        adjusted_financials=ADJUSTED,
        graph_slice={"nodes": [], "edges": []},
    )


def test_no_spa_supplied_is_checklist_not_document_review() -> None:
    result = _run(None)
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.SPA_REVIEW)
    assert stage.status is StageStatus.BLOCKED
    assessment = result.spa_assessment
    assert assessment is not None
    assert assessment.level == "term_sheet"
    assert assessment.issues == []
    assert set(assessment.missing_inputs) >= {
        "side",
        "governing_jurisdiction",
        "price_mechanism",
        "client_priorities",
        "spa_or_term_sheet_source_refs",
    }
    assert "not legal advice" in assessment.label


def test_issues_route_and_link_to_findings() -> None:
    result = _run(FULL)
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.SPA_REVIEW)
    assert stage.status is StageStatus.COMPLETE
    assessment = result.spa_assessment
    assert assessment is not None and assessment.level == "document_review"
    by_id = {i.finding_id: i for i in assessment.issues}
    assert by_id["01J0FND0000000000000000001"].routing.value == "price"
    assert by_id["01J0FND0000000000000000001"].seller_position == "excluded from net debt"
    assert by_id["01J0FND0000000000000000002"].routing.value == "indemnity"
    assert by_id["01J0FND0000000000000000003"].routing.value == "warranty"
    assert by_id["01J0FND0000000000000000004"].category == "nwc"
    assert all(i.evidence_refs and i.counsel_question for i in assessment.issues)
    assert result.spa_issues == assessment.issues
    # No legal-opinion language in generated output.
    text = assessment.model_dump_json().lower()
    for banned in ("we recommend", "you must", "legally binding", "in our opinion"):
        assert banned not in text


def test_double_count_shared_adjustment_detected() -> None:
    spa = {
        **FULL,
        "accepted_findings": [
            _finding("01J0FND0000000000000000001", related_adjustment_ulids=["adj-1"]),
            _finding(
                "01J0FND0000000000000000004",
                price_destination="working_capital",
                related_adjustment_ulids=["adj-1"],
            ),
        ],
    }
    result = _run(spa)
    assessment = result.spa_assessment
    assert assessment is not None
    checks = {c.check_id: c.status for c in assessment.double_count_checks}
    assert checks["net_debt_nwc_shared_adjustments"] == "fail"
    stage = next(s for s in result.stages if s.workstream is WorkstreamId.SPA_REVIEW)
    assert stage.status is StageStatus.PARTIAL


def test_only_accepted_findings_and_market_practice_support() -> None:
    with pytest.raises(ValidationError):
        SpaInputs.model_validate(
            {"accepted_findings": [_finding("01J0FND0000000000000000009", status="proposed")]}
        )
    with pytest.raises(ValidationError):
        MarketPracticeClaim.model_validate(
            {"claim": "Market standard is X", "jurisdiction": "France"}
        )
    ok = MarketPracticeClaim.model_validate(
        {
            "claim": "Locked box common in sponsor deals",
            "jurisdiction": "France",
            "counsel_confirmed_by": "counsel-1",
        }
    )
    assert ok.counsel_confirmed_by == "counsel-1"


def test_issue_support_grade_f3_provenance_and_inheritance() -> None:
    """F3: precise citation derives B; finding grade inherited; system-only C."""
    spa = {
        **FULL,
        "accepted_findings": [
            _finding("01J0FND0000000000000000001"),  # document p.7 -> B
            _finding(
                "01J0FND0000000000000000005",
                title="Graded finding",
                support_grade="A",
            ),
            _finding(
                "01J0FND0000000000000000006",
                title="System-only evidence",
                source_refs=[{"kind": "system", "label": "adjusted_financials_source_ref:x"}],
            ),
        ],
    }
    assessment = _run(spa).spa_assessment
    assert assessment is not None
    grades = {i.finding_id: i.support_grade for i in assessment.issues}
    assert grades["01J0FND0000000000000000001"].value == "B"  # type: ignore[union-attr]
    assert grades["01J0FND0000000000000000005"].value == "A"  # type: ignore[union-attr]
    assert grades["01J0FND0000000000000000006"].value == "C"  # type: ignore[union-attr]
    assert "not legal advice" in assessment.label


def test_legacy_spa_issue_without_grade_validates_ungraded() -> None:
    from fany_config.diligence import SpaIssue

    issue = SpaIssue.model_validate(
        {"finding_id": "f1", "definition": "legacy", "evidence_refs": [REF]}
    )
    assert issue.support_grade is None
