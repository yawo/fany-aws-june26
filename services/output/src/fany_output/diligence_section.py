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
                citations=citations,
            )
        )
    # Accepted conclusions first, then the rest in register order.
    findings.sort(key=lambda row: not row.eligible_as_conclusion)
    recon = parsed.reconciliation_assessment
    assessment = parsed.ingestion_assessment or {}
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
