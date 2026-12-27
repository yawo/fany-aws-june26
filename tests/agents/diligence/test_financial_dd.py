"""DD Milestone 4: FDD finding register adapter."""

from __future__ import annotations

import copy

from fany_agents.diligence.financial_dd import build_finding_register
from fany_config.adjusted_financials import (
    AdjustedFinancials,
    AdjustmentLine,
    FlagLine,
    ReportedFinancials,
)
from fany_config.diligence import (
    ConclusionStatus,
    DiligenceContext,
    PriceDestination,
    SourceKind,
)

DEAL = "01J0DEAL000000000000000001"
RUN = "01J0RUN0000000000000000001"
DOC = "01J0DOC0000000000000000001"
LI = "01J0LI0000000000000000REV"
ADJ = "01J0ADJ0000000000000000001"
FLAG = "01J0F1AG000000000000000001"
GRAPH = {
    "nodes": [
        {
            "ulid": LI,
            "label": "LineItem",
            "source_document_ulid": DOC,
            "page": 7,
        }
    ],
    "edges": [],
}


def _adjusted() -> AdjustedFinancials:
    return AdjustedFinancials(
        deal_id=DEAL,
        run_id=RUN,
        reported=ReportedFinancials(deal_id=DEAL, period="FY2024", ebitda=1_000_000.0),
        adjustments=[
            AdjustmentLine(
                ulid=ADJ,
                deal_id=DEAL,
                line_item_ulid=LI,
                delta_amount=-100_000.0,
                rationale="one-off restructuring add-back reversal",
                confidence=0.9,
                rule_id="R-1",
                rule_version="2026.1",
                agent_name="expense",
                source_refs=[LI],
                one_off=True,
            )
        ],
        adjusted=ReportedFinancials(deal_id=DEAL, period="FY2024", ebitda=900_000.0),
        flags=[
            FlagLine(
                ulid=FLAG,
                deal_id=DEAL,
                target_ulid=LI,
                category="revenue_recognition",
                materiality="high",
                confidence=0.7,
                recommended_verification="inspect cut-off",
                source_refs=[LI],
            )
        ],
        confidence=0.85,
    )


def test_adjustment_and_flag_mapping_with_provenance() -> None:
    findings, open_items, conclusion = build_finding_register(
        adjusted=_adjusted(),
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    assert len(findings) == 2
    adj, flag = findings
    assert adj.related_adjustment_ulids == [ADJ]
    assert adj.category == "unclassified"  # never inferred from rationale
    assert adj.amount == -100_000.0
    assert adj.currency == "EUR"
    assert adj.price_destination is PriceDestination.EBITDA_ADJUSTMENT
    assert adj.price_impact_amount == -800_000.0  # deterministic: delta x multiple
    assert adj.price_impact_status == "assessed"
    assert adj.source_refs[0].kind is SourceKind.DOCUMENT
    assert adj.source_refs[0].document_id == DOC
    assert adj.source_refs[0].page == 7
    assert flag.related_flag_ulids == [FLAG]
    assert flag.amount is None  # no invented flag impact
    assert flag.price_destination is PriceDestination.MONITOR
    assert flag.price_impact_status == "not_assessed"
    assert open_items == []
    assert conclusion is ConclusionStatus.SUPPORTED


def test_missing_multiple_leaves_impact_not_assessed_with_open_item() -> None:
    findings, open_items, _ = build_finding_register(
        adjusted=_adjusted(), context=DiligenceContext(), run_id=RUN, graph_slice=GRAPH
    )
    assert findings[0].price_impact_amount is None
    assert findings[0].price_impact_status == "not_assessed"
    assert any("multiple" in item.title.lower() for item in open_items)


def test_missing_source_refs_surface_open_items() -> None:
    adjusted = _adjusted()
    adjusted.adjustments[0].source_refs = []
    adjusted.flags[0].source_refs = []
    findings, open_items, conclusion = build_finding_register(
        adjusted=adjusted,
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    assert all(not f.source_refs for f in findings)
    assert len([i for i in open_items if "evidence missing" in i.title.lower()]) == 2
    assert conclusion is ConclusionStatus.PARTIAL


def test_stable_ids_across_replay_and_no_duplicates() -> None:
    kwargs = dict(
        adjusted=_adjusted(),
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    first, _, _ = build_finding_register(**kwargs)  # type: ignore[arg-type]
    second, _, _ = build_finding_register(**kwargs)  # type: ignore[arg-type]
    assert [f.id for f in first] == [f.id for f in second]
    assert len({f.id for f in first}) == len(first)


def test_adjusted_financials_unchanged_by_mapping() -> None:
    adjusted = _adjusted()
    before = copy.deepcopy(adjusted.model_dump(mode="json"))
    build_finding_register(
        adjusted=adjusted,
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    assert adjusted.model_dump(mode="json") == before
    # Bridge invariant untouched: reported + deltas = adjusted.
    assert adjusted.reported.ebitda is not None and adjusted.adjusted.ebitda is not None
    assert (
        adjusted.reported.ebitda + sum(a.delta_amount for a in adjusted.adjustments)
        == adjusted.adjusted.ebitda
    )


def test_support_grades_populated_from_provenance() -> None:
    """F2: precise document citation earns B (register ceiling, never A)."""
    from fany_config.diligence import FddSupportGrade

    findings, _, conclusion = build_finding_register(
        adjusted=_adjusted(),
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    assert [f.support_grade for f in findings] == [FddSupportGrade.B, FddSupportGrade.B]
    assert conclusion is ConclusionStatus.SUPPORTED


def test_support_grade_system_only_refs_grade_c_and_cap_conclusion() -> None:
    """F2: refs unresolved to a document are unsupported assertions (C);
    grade C/D cannot move the headline conclusion (skill rule)."""
    from fany_config.diligence import FddSupportGrade

    findings, _, conclusion = build_finding_register(
        adjusted=_adjusted(),
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice={"nodes": [], "edges": []},  # refs stay system labels
    )
    assert all(f.source_refs for f in findings)
    assert [f.support_grade for f in findings] == [FddSupportGrade.C, FddSupportGrade.C]
    assert conclusion is ConclusionStatus.PARTIAL


def test_support_grade_uncited_is_lowest_grade_d() -> None:
    from fany_config.diligence import FddSupportGrade

    adjusted = _adjusted()
    adjusted.adjustments[0].source_refs = []
    adjusted.flags[0].source_refs = []
    findings, _, conclusion = build_finding_register(
        adjusted=adjusted,
        context=DiligenceContext(deal_multiple=8.0),
        run_id=RUN,
        graph_slice=GRAPH,
    )
    assert [f.support_grade for f in findings] == [FddSupportGrade.D, FddSupportGrade.D]
    assert conclusion is ConclusionStatus.PARTIAL


def test_support_grade_derivation_rules() -> None:
    from fany_agents.diligence.financial_dd import support_grade_for_refs
    from fany_config.diligence import DiligenceSourceRef, FddSupportGrade

    doc = DiligenceSourceRef(kind=SourceKind.DOCUMENT, document_id=DOC, page=7)
    sheet = DiligenceSourceRef(
        kind=SourceKind.DOCUMENT, document_id=DOC, sheet="TB", cell_range="A3:E6"
    )
    system = DiligenceSourceRef(kind=SourceKind.SYSTEM, label="adjusted_financials_source_ref:x")
    assumption = DiligenceSourceRef(kind=SourceKind.ASSUMPTION, label="management estimate")
    explicit_a = DiligenceSourceRef(
        kind=SourceKind.DOCUMENT, document_id=DOC, page=7, fdd_grade=FddSupportGrade.A
    )
    assert support_grade_for_refs([doc]) is FddSupportGrade.B
    assert support_grade_for_refs([sheet]) is FddSupportGrade.B
    assert support_grade_for_refs([system]) is FddSupportGrade.C
    assert support_grade_for_refs([assumption]) is FddSupportGrade.D
    assert support_grade_for_refs([]) is FddSupportGrade.D
    # An explicit grade on a ref is honoured (strongest wins); the register
    # itself never mints A from provenance alone.
    assert support_grade_for_refs([doc, explicit_a]) is FddSupportGrade.A
