"""Build the DD report section from a persisted diligence result (M8).

Pure assembly, no computation: conclusion status, reliability gating and
finding amounts come from the diligence result exactly as produced
(M3–M7). The builder only enforces presentation honesty:

- only ``accepted`` findings are eligible conclusions; proposed / in-review
  / disputed / not-assessed findings keep their status label;
- a numeric amount renders only with a resolvable source citation or an
  explicit assumption label, otherwise it is withheld and labelled
  ``not assessed`` (plan §3.4) — never an uncited number;
- skipped/blocked workstreams (CDD/LBO/SPA until their milestones) stay
  visible with their reason instead of disappearing.
"""

from __future__ import annotations

from typing import Any

from fany_config.diligence import DiligenceResult, FindingStatus, SourceKind

from fany_output.contracts import (
    DiligenceFindingRow,
    DiligenceOpenItemRow,
    DiligenceSection,
    DiligenceStageRow,
)


def _citation(ref: Any) -> str:
    if ref.kind is SourceKind.DOCUMENT:
        loc = f"p.{ref.page}" if ref.page is not None else f"{ref.sheet}!{ref.cell_range}"
        return f"document {ref.document_id} {loc}"
    if ref.kind is SourceKind.EXTERNAL:
        return f"{ref.external_title} ({ref.external_url})"
    if ref.kind is SourceKind.ASSUMPTION:
        return f"assumption: {ref.label}"
    return str(ref.label or ref.document_id or ref.id)


def build_diligence_section(result: dict[str, Any]) -> DiligenceSection:
    """Validate a persisted ``DiligenceResult`` dict into a report section."""
    parsed = DiligenceResult.model_validate(result)
    findings: list[DiligenceFindingRow] = []
    counts: dict[str, int] = {}
    for finding in parsed.findings:
        counts[finding.status.value] = counts.get(finding.status.value, 0) + 1
        citations = [_citation(ref) for ref in finding.source_refs]
        amount = finding.amount
        amount_label: str | None = None
        if amount is not None and not citations:
            # Uncited numeric claim: withhold the number, say so explicitly.
            amount = None
            amount_label = "not assessed (no source citation)"
        price_impact = finding.price_impact_amount
        if price_impact is not None and not citations:
            price_impact = None
        findings.append(
            DiligenceFindingRow(
                finding_id=str(finding.id),
                title=finding.title,
                category=finding.category,
                status=finding.status.value,
                eligible_as_conclusion=finding.status is FindingStatus.ACCEPTED,
                amount=amount,
                currency=finding.currency if amount is not None else None,
                amount_label=amount_label,
                price_destination=finding.price_destination.value,
                price_impact_amount=price_impact,
                reviewer=finding.reviewer,
                support_grade=(finding.support_grade.value if finding.support_grade else None),
                citations=citations,
            )
        )
    # Accepted conclusions first, then the rest in register order.
    findings.sort(key=lambda row: not row.eligible_as_conclusion)
    recon = parsed.reconciliation_assessment
    assessment = parsed.ingestion_assessment or {}
    summaries: list[str] = []
    model = parsed.model_assessment
    if model is not None:
        line = (
            f"lbo_review: {model.status} ({model.case.value} case, "
            f"reliability gate {model.reliability_gate})"
        )
        if model.missing_inputs:
            line += f"; missing inputs: {', '.join(model.missing_inputs)}"
        failed = [c.check_id for c in model.integrity_checks if c.status == "fail"]
        if failed:
            line += f"; integrity failures: {', '.join(failed)}"
        if model.irr is not None:
            line += f"; IRR {model.irr:.1%} (models engine)"
            if model.target_irr_hurdle is not None:
                line += f" vs hurdle {model.target_irr_hurdle:.1%}: {'met' if model.hurdle_met else 'not met'}"
        summaries.append(line)
    commercial = parsed.commercial_case
    if commercial is not None:
        line = f"commercial_dd: {commercial.status}"
        if commercial.code_name:
            line += f" (code name {commercial.code_name})"
        supported = sum(1 for d in commercial.drivers if d.status.value == "supported")
        line += f"; drivers supported {supported}/{len(commercial.drivers)}"
        line += f"; market claims {len(commercial.market_claims)}"
        if commercial.stale_claim_ids:
            line += f" ({len(commercial.stale_claim_ids)} stale)"
        line += f"; customer evidence {len(commercial.customer_evidence)}"
        if commercial.bottom_up_total is not None:
            line += (
                f"; bottom-up market size {commercial.bottom_up_total:,.0f} "
                f"{commercial.bottom_up_currency or ''} (separate from target revenue)"
            )
        line += (
            "; reviewed, flows to FDD/LBO"
            if commercial.flows_to_fdd_lbo
            else "; not reviewed, excluded from FDD/LBO"
        )
        summaries.append(line)
    spa = parsed.spa_assessment
    if spa is not None:
        routes: dict[str, int] = {}
        for issue in spa.issues:
            routes[issue.routing.value] = routes.get(issue.routing.value, 0) + 1
        line = f"spa_review: {spa.status} ({spa.level}; {spa.label})"
        line += f"; issues {len(spa.issues)}"
        grades: dict[str, int] = {}
        for issue in spa.issues:
            grade = issue.support_grade.value if issue.support_grade else "—"
            grades[grade] = grades.get(grade, 0) + 1
        if grades:
            line += f"; issue support grades {dict(sorted(grades.items()))}"
        if routes:
            line += f" routed {routes}"
        if spa.missing_inputs:
            line += f"; missing inputs: {', '.join(spa.missing_inputs)}"
        summaries.append(line)
    return DiligenceSection(
        workflow=parsed.workflow.value,
        workflow_version=parsed.workflow_version,
        schema_version=parsed.schema_version,
        as_of=parsed.generated_at.isoformat(),
        conclusion_status=parsed.conclusion_status.value,
        reliability=recon.reliability.value if recon is not None else None,
        conditional=bool(recon.conditional) if recon is not None else False,
        conditional_reasons=list(recon.conditional_reasons) if recon is not None else [],
        readiness=assessment.get("readiness"),
        stages=[
            DiligenceStageRow(
                workstream=stage.workstream.value,
                status=stage.status.value,
                reason=stage.reason,
                skill_id=stage.skill_id,
                skill_version=stage.skill_version,
            )
            for stage in parsed.stages
        ],
        findings=findings,
        open_items=[
            DiligenceOpenItemRow(
                title=item.title,
                why_it_matters=item.why_it_matters,
                status=item.status.value,
                blocking_workstreams=[ws.value for ws in item.blocking_workstreams],
            )
            for item in parsed.open_items
        ],
        finding_counts=counts,
        workstream_summaries=summaries,
    )


def unavailable_section(reason: str) -> DiligenceSection:
    """Configured diligence loader failed: report says so, never silently
    renders as a legacy (no-diligence) report."""
    return DiligenceSection(
        available=False,
        unavailable_reason=reason,
        conclusion_status="not_assessed",
    )


__all__ = ["build_diligence_section", "unavailable_section"]
