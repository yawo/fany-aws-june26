"""Diligence workstream execution (DD Milestone 3).

Runs after graph/rule inputs and the specialist router resolve, before the
final response. Deterministic orchestration only: stage lifecycle, data-room
readiness counts, explicit skipped/blocked states. Findings are adapted in
Milestone 4 (``financial_dd.py``). A diligence failure yields a partial/failed
diligence result; it never changes legacy agent-run status semantics.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fany_config.diligence import (
    ConclusionStatus,
    DiligenceFinding,
    DiligenceRequest,
    DiligenceResult,
    DiligenceSourceRef,
    DiligenceStage,
    FindingStatus,
    OpenItem,
    PriceDestination,
    SourceKind,
    StageStatus,
    WorkstreamId,
    WorkstreamResult,
)
from fany_config.ids import deterministic_id  # re-exported for compat (M6)
from fany_config.reconciliation import (
    CheckStatus,
    ReconciliationAssessment,
    Reliability,
)

from fany_agents.diligence.catalog import PROMPT_TEMPLATE_VERSION, validate_catalog
from fany_agents.diligence.planner import PlannedWorkstream, plan_workstreams


def _now() -> datetime:
    return datetime.now(UTC)


def _stage(planned: PlannedWorkstream, status: StageStatus, **kw: Any) -> DiligenceStage:
    return DiligenceStage(
        stage_id=f"diligence:{planned.workstream.value}",
        workstream=planned.workstream,
        status=status,
        skill_id=planned.spec.skill_id,
        skill_version=planned.spec.skill_version,
        **kw,
    )


def _emit(progress_sink: Any | None, run_id: str, stage: DiligenceStage) -> None:
    if progress_sink is not None:
        progress_sink(
            run_id,
            stage.stage_id,
            status=stage.status.value,
            workstream=stage.workstream.value,
        )


def _data_room_assessment(graph_slice: dict[str, Any]) -> dict[str, Any]:
    nodes = [n for n in graph_slice.get("nodes", []) if isinstance(n, dict)]
    documents = [n for n in nodes if n.get("label") == "SourceDocument"]
    line_items = [n for n in nodes if n.get("label") == "LineItem"]
    with_provenance = [
        n for n in line_items if n.get("source_document_ulid") and n.get("page") is not None
    ]
    return {
        "document_count": len(documents),
        "line_item_count": len(line_items),
        "line_items_with_page_provenance": len(with_provenance),
        "readiness": (
            "ready"
            if documents and line_items
            else "partial"
            if documents or line_items
            else "blocked"
        ),
    }


def _reconciliation_gate(
    recon: ReconciliationAssessment, *, deal_id: str, run_id: str
) -> tuple[list[DiligenceFinding], list[OpenItem]]:
    """M7 gate artifacts: proposed findings for failed tie-outs with a
    quantified difference, deterministic open items for every failure,
    missing period and the review queue. Records are never modified."""
    findings: list[DiligenceFinding] = []
    open_items: list[OpenItem] = []
    records_by_id = {r.id: r for r in recon.records}
    for check in recon.checks:
        if check.status is not CheckStatus.FAIL:
            continue
        finding_id = deterministic_id(run_id, "finding", "reconciliation", check.check_id)
        if check.difference is not None and check.currency:
            refs: list[DiligenceSourceRef] = []
            for record_id in check.input_record_ids[:20]:
                record = records_by_id.get(record_id)
                if record is None:
                    continue
                if record.document_id:
                    refs.append(
                        DiligenceSourceRef(
                            id=deterministic_id(finding_id, "ref", record_id),
                            kind=SourceKind.DOCUMENT,
                            label=f"normalized_record:{record_id}",
                            document_id=record.document_id,
                            sheet=record.sheet,
                            cell_range=record.cell_range,
                            extraction_method="fany_diligence_workbook",
                        )
                    )
                else:
                    refs.append(
                        DiligenceSourceRef(
                            id=deterministic_id(finding_id, "ref", record_id),
                            kind=SourceKind.SYSTEM,
                            label=f"{record.sheet}!{record.cell_range}",
                            sheet=record.sheet,
                            cell_range=record.cell_range,
                            extraction_method="fany_diligence_workbook",
                        )
                    )
            findings.append(
                DiligenceFinding(
                    id=finding_id,
                    deal_id=deal_id,
                    run_id=run_id,
                    workstream=WorkstreamId.DATA_ROOM,
                    category="reconciliation",
                    title="Figures do not tie out",
                    description=check.exception
                    or "The workbook and the annual accounts disagree on this figure.",
                    period=check.period,
                    amount=float(check.difference),
                    currency=check.currency,
                    confidence=1.0,
                    status=FindingStatus.PROPOSED,
                    price_destination=PriceDestination.NOT_ASSESSED,
                    rationale=(
                        f"Workbook: {check.left}; accounts: {check.right}; "
                        f"difference: {check.difference} (tolerance {check.tolerance_abs})"
                    ),
                    source_refs=refs,
                    rule_id=check.kind,
                    rule_version=recon.version,
                )
            )
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "reconciliation", check.check_id),
                title=f"Explain why these figures do not tie out ({check.period})"
                if check.period
                else "Explain why these figures do not tie out",
                why_it_matters=check.exception
                or "Until the difference is explained, figures built on this workbook cannot be trusted.",
                blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                related_finding_ids=[finding_id]
                if findings and findings[-1].id == finding_id
                else [],
            )
        )
    if recon.review_queue:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "reconciliation", "review_queue"),
                title=f"Review {len(recon.review_queue)} account(s) we could not map",
                why_it_matters="Unmapped accounts are left out of the cross-checks, so totals may be incomplete.",
                blocking_workstreams=[WorkstreamId.DATA_ROOM],
            )
        )
    if recon.reliability is Reliability.LOW:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "reconciliation", "low_reliability"),
                title="Reconciliation reliability is low; downstream results are conditional",
                why_it_matters="; ".join(recon.conditional_reasons) or "low reliability",
                blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
            )
        )
    return findings, open_items


def execute_diligence(
    *,
    request_snapshot: dict[str, Any],
    deal_id: str,
    run_id: str,
    adjusted_financials: dict[str, Any] | None,
    graph_slice: dict[str, Any],
    progress_sink: Any | None = None,
    reconciliation: ReconciliationAssessment | dict[str, Any] | None = None,
    enabled_workstreams: frozenset[str] | set[str] | None = None,
) -> DiligenceResult:
    # M12 rollout flags: when the operator config supplies an enabled set,
    # workstreams outside it report skipped/feature_flag_disabled — never
    # silently omitted, never executed. None = catalog capability (tests /
    # explicit internal calls); production harness passes Settings flags.
    # M7: absent reconciliation = not assessed (assessment stays None and
    # legacy behaviour is unchanged); it is never treated as high.
    recon = (
        ReconciliationAssessment.model_validate(reconciliation)
        if isinstance(reconciliation, dict)
        else reconciliation
    )
    validate_catalog()
    request = DiligenceRequest.model_validate(request_snapshot)
    planned = plan_workstreams(request)
    stages: list[DiligenceStage] = []
    open_items: list[OpenItem] = []
    findings: list[Any] = []
    model_assessment: Any = None
    commercial_case: Any = None
    spa_assessment: Any = None
    conclusion = ConclusionStatus.NOT_ASSESSED
    workstream_results: list[WorkstreamResult] = []
    assessment = _data_room_assessment(graph_slice or {})
    if recon is not None:
        assessment = {
            **assessment,
            "reconciliation_reliability": recon.reliability.value,
            "reconciliation_version": recon.version,
            "reconciliation_coverage": recon.coverage,
            "reconciliation_conditional": recon.conditional,
            "readiness": (
                "blocked"
                if recon.record_count == 0
                else "ready"
                if recon.reliability is Reliability.HIGH
                else "partial"
            ),
        }

    for item in planned:
        ws = item.workstream
        started = _now()
        if not item.spec.enabled:
            stage = _stage(
                item,
                StageStatus.SKIPPED,
                started_at=started,
                finished_at=_now(),
                reason="not_enabled_in_phase",
            )
        elif enabled_workstreams is not None and ws.value not in enabled_workstreams:
            stage = _stage(
                item,
                StageStatus.SKIPPED,
                started_at=started,
                finished_at=_now(),
                reason="feature_flag_disabled",
            )
        elif ws is WorkstreamId.DATA_ROOM:
            if assessment["readiness"] == "blocked":
                stage = _stage(
                    item,
                    StageStatus.BLOCKED,
                    started_at=started,
                    finished_at=_now(),
                    reason="no extracted documents or line items available",
                )
                open_items.append(
                    OpenItem(
                        id=deterministic_id(run_id, "open", "data_room", "no_documents"),
                        title="Upload and extract data-room financial statements",
                        why_it_matters="FDD cannot assess figures without extracted statements",
                        blocking_workstreams=[WorkstreamId.DATA_ROOM, WorkstreamId.FINANCIAL_DD],
                    )
                )
            elif assessment["readiness"] == "partial":
                stage = _stage(
                    item,
                    StageStatus.PARTIAL,
                    started_at=started,
                    finished_at=_now(),
                    reason="documents or line items missing; readiness is partial",
                    evidence_count=int(assessment["line_item_count"]),
                    result_count=int(assessment["document_count"]),
                )
            else:
                stage = _stage(
                    item,
                    StageStatus.COMPLETE,
                    started_at=started,
                    finished_at=_now(),
                    evidence_count=int(assessment["line_items_with_page_provenance"]),
                    result_count=int(assessment["document_count"]),
                )
        elif ws is WorkstreamId.FINANCIAL_DD:
            if not adjusted_financials:
                stage = _stage(
                    item,
                    StageStatus.BLOCKED,
                    started_at=started,
                    finished_at=_now(),
                    reason="adjusted financials unavailable",
                )
                open_items.append(
                    OpenItem(
                        id=deterministic_id(run_id, "open", "financial_dd", "no_adjusted"),
                        title="Produce adjusted financials before FDD synthesis",
                        why_it_matters="Finding register derives from adjustments and flags",
                        blocking_workstreams=[WorkstreamId.FINANCIAL_DD],
                    )
                )
            else:
                from fany_config.adjusted_financials import AdjustedFinancials

                from fany_agents.diligence.financial_dd import build_finding_register

                findings, finding_open, conclusion = build_finding_register(
                    adjusted=AdjustedFinancials.model_validate(adjusted_financials),
                    context=request.context,
                    run_id=run_id,
                    graph_slice=graph_slice,
                )
                open_items.extend(finding_open)
                stage = _stage(
                    item,
                    StageStatus.COMPLETE,
                    started_at=started,
                    finished_at=_now(),
                    evidence_count=sum(len(f.source_refs) for f in findings),
                    result_count=len(findings),
                )
        elif ws is WorkstreamId.COMMERCIAL_DD:
            from fany_agents.diligence.commercial_dd import build_commercial_case

            commercial_case, stage_status, reason, cdd_open = build_commercial_case(
                inputs=request.commercial_inputs,
                run_id=run_id,
            )
            open_items.extend(cdd_open)
            stage = _stage(
                item,
                stage_status,
                started_at=started,
                finished_at=_now(),
                reason=reason,
                evidence_count=len(commercial_case.market_claims)
                + len(commercial_case.customer_evidence),
                result_count=len(commercial_case.drivers),
            )
        elif ws is WorkstreamId.LBO_REVIEW:
            from fany_config.adjusted_financials import AdjustedFinancials

            from fany_agents.diligence.lbo_review import build_model_assessment

            adjusted_obj = (
                AdjustedFinancials.model_validate(adjusted_financials)
                if adjusted_financials
                else None
            )
            model_assessment, stage_status, reason, lbo_open = build_model_assessment(
                adjusted=adjusted_obj,
                findings=findings,
                context=request.context,
                model_inputs=request.model_inputs,
                reconciliation=recon,
                run_id=run_id,
            )
            open_items.extend(lbo_open)
            stage = _stage(
                item,
                stage_status,
                started_at=started,
                finished_at=_now(),
                reason=reason,
                evidence_count=sum(len(i.source_refs) for i in model_assessment.inputs),
                result_count=len(model_assessment.inputs),
            )
        elif ws is WorkstreamId.SPA_REVIEW:
            from fany_agents.diligence.spa_review import build_spa_assessment

            spa_assessment, stage_status, reason, spa_open = build_spa_assessment(
                inputs=request.spa_inputs,
                run_findings=findings,
                run_id=run_id,
            )
            open_items.extend(spa_open)
            stage = _stage(
                item,
                stage_status,
                started_at=started,
                finished_at=_now(),
                reason=reason,
                evidence_count=sum(len(i.evidence_refs) for i in spa_assessment.issues),
                result_count=len(spa_assessment.issues),
            )
        else:  # pragma: no cover - catalog covers all IDs
            stage = _stage(item, StageStatus.SKIPPED, reason="not_enabled_in_phase")
        stages.append(stage)
        _emit(progress_sink, run_id, stage)
        workstream_results.append(
            WorkstreamResult(
                workstream=ws,
                skill_id=item.spec.skill_id,
                skill_version=item.spec.skill_version,
                status=stage.status,
                prerequisites=list(item.spec.prerequisites),
                outputs={"stage_id": stage.stage_id},
                prompt_template_version=PROMPT_TEMPLATE_VERSION,
            )
        )

    if recon is not None:
        gate_findings, gate_open = _reconciliation_gate(recon, deal_id=deal_id, run_id=run_id)
        findings.extend(gate_findings)
        open_items.extend(gate_open)
        if recon.reliability is Reliability.LOW and conclusion is ConclusionStatus.SUPPORTED:
            conclusion = ConclusionStatus.PARTIAL

    if (
        model_assessment is not None
        and commercial_case is not None
        and not commercial_case.flows_to_fdd_lbo
    ):
        # M10.5: only reviewed commercial cases flow into FDD/LBO.
        model_assessment.conditional = True
        model_assessment.conditional_reasons.append(
            "commercial case not reviewed; excluded from LBO inputs"
        )

    return DiligenceResult(
        workflow=request.workflow,
        selected_workstreams=[p.workstream for p in planned],
        context_snapshot=request.context,
        stages=stages,
        findings=findings,
        open_items=open_items,
        workstream_results=workstream_results,
        conclusion_status=conclusion,
        ingestion_assessment=assessment,
        reconciliation_assessment=recon,
        commercial_case=commercial_case,
        model_assessment=model_assessment,
        spa_assessment=spa_assessment,
        spa_issues=spa_assessment.issues if spa_assessment is not None else None,
    )


__all__ = ["deterministic_id", "execute_diligence"]
