"""FDD finding register adapter (DD Milestone 4).

Converts existing ``AdjustedFinancials`` adjustments/flags into proposed,
sourced, reviewable findings. Deterministic only: no category/recurrence is
inferred from rationale text, no price impact is invented, and
``AdjustedFinancials`` itself is never mutated (it remains the sole source
of adjusted EBITDA).
"""

from __future__ import annotations

import copy
from typing import Any

from fany_config.adjusted_financials import AdjustedFinancials
from fany_config.diligence import (
    ConclusionStatus,
    DiligenceContext,
    DiligenceFinding,
    DiligenceSourceRef,
    FddSupportGrade,
    FindingStatus,
    OpenItem,
    PriceDestination,
    SourceKind,
    WorkstreamId,
)

from fany_agents.diligence.runner import deterministic_id


def _source_refs(
    raw_refs: list[str],
    *,
    finding_key: str,
    graph_nodes: dict[str, dict[str, Any]],
) -> list[DiligenceSourceRef]:
    refs: list[DiligenceSourceRef] = []
    for raw in raw_refs:
        node = graph_nodes.get(raw)
        if node and node.get("source_document_ulid") and node.get("page") is not None:
            refs.append(
                DiligenceSourceRef(
                    id=deterministic_id(finding_key, "ref", raw),
                    kind=SourceKind.DOCUMENT,
                    label=f"line_item:{raw}",
                    document_id=str(node["source_document_ulid"]),
                    page=int(node["page"]),
                    extraction_method="graph_line_item_provenance",
                )
            )
        else:
            refs.append(
                DiligenceSourceRef(
                    id=deterministic_id(finding_key, "ref", raw),
                    kind=SourceKind.SYSTEM,
                    label=f"adjusted_financials_source_ref:{raw}",
                    extraction_method="adjusted_financials_source_ref",
                )
            )
    return refs


def support_grade_for_refs(refs: list[DiligenceSourceRef]) -> FddSupportGrade:
    """Deterministic FDD support grade from provenance only (F2).

    Skill semantics: A = reconciled to audited accounts/ledger/bank/signed
    contract; B = management-provided and consistent; C = unsupported
    assertion; D = estimate/assumption. The register alone cannot prove
    reconciliation to audited sources, so B is its ceiling unless a source
    ref carries an explicit grade (honoured, strongest wins). A precise
    document citation (page, or sheet+cell) earns B; refs that never
    resolve to a document (system labels) earn C; no refs or assumption-only
    refs earn D (lowest, explicitly not assessed as evidence). Confidence
    is a separate field and never feeds the grade.
    """
    explicit = [ref.fdd_grade for ref in refs if ref.fdd_grade is not None]
    if explicit:
        return min(explicit, key=lambda g: "ABCD".index(g.value))
    if any(
        ref.kind is SourceKind.DOCUMENT
        and ref.document_id
        and (ref.page is not None or (ref.sheet and ref.cell_range))
        for ref in refs
    ):
        return FddSupportGrade.B
    if any(ref.kind is not SourceKind.ASSUMPTION for ref in refs):
        return FddSupportGrade.C
    return FddSupportGrade.D


def _is_material(
    amount: float, context: DiligenceContext, adjusted_ebitda: float | None
) -> bool | None:
    thresholds: list[float] = []
    if context.materiality.amount is not None:
        thresholds.append(context.materiality.amount)
    if context.materiality.percent_ebitda is not None and adjusted_ebitda:
        thresholds.append(abs(adjusted_ebitda) * context.materiality.percent_ebitda)
    if not thresholds:
        return None
    return abs(amount) >= min(thresholds)


def build_finding_register(
    *,
    adjusted: AdjustedFinancials,
    context: DiligenceContext,
    run_id: str,
    graph_slice: dict[str, Any] | None = None,
) -> tuple[list[DiligenceFinding], list[OpenItem], ConclusionStatus]:
    """Map adjustments/flags to findings; stable IDs, no invented impacts."""
    before = copy.deepcopy(adjusted.model_dump(mode="json"))
    graph_nodes = {
        str(n["ulid"]): n
        for n in (graph_slice or {}).get("nodes", [])
        if isinstance(n, dict) and n.get("ulid")
    }
    period = adjusted.reported.period
    adjusted_ebitda = adjusted.adjusted.ebitda
    findings: list[DiligenceFinding] = []
    open_items: list[OpenItem] = []
    seen: set[str] = set()

    for adj in adjusted.adjustments:
        finding_id = deterministic_id(run_id, "finding", "adjustment", adj.ulid)
        if finding_id in seen:
            continue
        seen.add(finding_id)
        refs = _source_refs(list(adj.source_refs), finding_key=finding_id, graph_nodes=graph_nodes)
        currency = context.currency
        impact: float | None = None
        impact_status = "not_assessed"
        if context.deal_multiple is not None and currency:
            impact = adj.delta_amount * context.deal_multiple
            impact_status = "assessed"
        finding = DiligenceFinding(
            id=finding_id,
            deal_id=adjusted.deal_id,
            run_id=run_id,
            workstream=WorkstreamId.FINANCIAL_DD,
            category="unclassified",  # AdjustmentLine has no structured category
            title=adj.rationale[:120] or "EBITDA adjustment",
            description=adj.rationale,
            metric="adjusted_ebitda",
            period=period,
            amount=adj.delta_amount if currency else None,
            currency=currency,
            support_grade=support_grade_for_refs(refs),
            confidence=max(0.0, min(1.0, adj.confidence)),
            status=FindingStatus.PROPOSED,
            price_destination=PriceDestination.EBITDA_ADJUSTMENT,
            price_impact_amount=impact,
            price_impact_status=impact_status,
            is_material=_is_material(adj.delta_amount, context, adjusted_ebitda),
            rationale=adj.rationale,
            source_refs=refs,
            related_adjustment_ulids=[adj.ulid],
            rule_id=adj.rule_id,
            rule_version=adj.rule_version,
            agent_name=adj.agent_name,
        )
        findings.append(finding)
        if not refs:
            open_items.append(
                OpenItem(
                    id=deterministic_id(run_id, "open", "missing_refs", adj.ulid),
                    title="Source evidence missing for this adjustment",
                    why_it_matters="A finding can only be accepted when it cites the document it came from.",
                    blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                    related_finding_ids=[finding_id],
                )
            )

    for flag in adjusted.flags:
        finding_id = deterministic_id(run_id, "finding", "flag", flag.ulid)
        if finding_id in seen:
            continue
        seen.add(finding_id)
        refs = _source_refs(list(flag.source_refs), finding_key=finding_id, graph_nodes=graph_nodes)
        findings.append(
            DiligenceFinding(
                id=finding_id,
                deal_id=adjusted.deal_id,
                run_id=run_id,
                workstream=WorkstreamId.FINANCIAL_DD,
                category=flag.category,
                title=flag.category.replace("_", " ").capitalize(),
                description=flag.recommended_verification,
                metric=None,
                period=period,
                amount=None,  # flags carry no structured amount; never invent one
                currency=None,
                support_grade=support_grade_for_refs(refs),
                confidence=max(0.0, min(1.0, flag.confidence)),
                status=FindingStatus.PROPOSED,
                price_destination=PriceDestination.MONITOR,
                price_impact_amount=None,
                price_impact_status="not_assessed",
                is_material=None,
                rationale=flag.recommended_verification,
                source_refs=refs,
                related_flag_ulids=[flag.ulid],
                rule_id=flag.rule_id,
                rule_version=flag.rule_version,
                agent_name=flag.agent_name,
            )
        )
        if not refs:
            open_items.append(
                OpenItem(
                    id=deterministic_id(run_id, "open", "missing_refs", flag.ulid),
                    title="Source evidence missing for this point",
                    why_it_matters="This point cannot be reviewed until it cites its source document.",
                    blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                    related_finding_ids=[finding_id],
                )
            )

    if findings and context.deal_multiple is None:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "missing_deal_multiple"),
                title="Deal multiple / enterprise value not supplied",
                why_it_matters=(
                    "Price impact of EBITDA findings stays not_assessed "
                    "until valuation inputs are provided"
                ),
                blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                related_finding_ids=[f.id for f in findings],
            )
        )
    if findings and not context.currency:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "missing_currency"),
                title="Reporting currency not supplied",
                why_it_matters="Monetary finding amounts require an explicit currency",
                blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                related_finding_ids=[f.id for f in findings],
            )
        )

    # Conclusion status from evidence coverage only — no investment
    # recommendation heuristic from confidence alone (plan M4.5).
    if not findings:
        conclusion = ConclusionStatus.NOT_ASSESSED
    elif (
        all(f.support_grade in (FddSupportGrade.A, FddSupportGrade.B) for f in findings)
        and adjusted.confidence >= 0.5
    ):
        conclusion = ConclusionStatus.SUPPORTED
    else:
        conclusion = ConclusionStatus.PARTIAL

    assert adjusted.model_dump(mode="json") == before, "mapping must not mutate AdjustedFinancials"
    return findings, open_items, conclusion


__all__ = ["build_finding_register", "support_grade_for_refs"]
