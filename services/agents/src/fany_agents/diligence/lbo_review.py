"""LBO review workstream: input provenance + reliability gating (DD M9).

This module deliberately contains **no model calculator** (checklist §9):
IRR/MOIC/sensitivities are computed only by the existing LBO engine in the
models service (``fany_models.lbo_review``). Here we map reviewed diligence
inputs into provenance envelopes, gate on reconciliation reliability, and
report every missing input instead of defaulting to seller figures.
"""

from __future__ import annotations

from fany_config.adjusted_financials import AdjustedFinancials
from fany_config.diligence import (
    DiligenceContext,
    DiligenceFinding,
    DiligenceSourceRef,
    FindingStatus,
    IntegrityCheckResult,
    ModelAssessment,
    ModelCase,
    ModelInputProvenance,
    ModelInputs,
    OpenItem,
    PriceDestination,
    SourceKind,
    StageStatus,
    WorkstreamId,
)
from fany_config.ids import deterministic_id
from fany_config.reconciliation import ReconciliationAssessment, Reliability

_REQUIRED_SCHEDULES = ("net_debt", "nwc", "capex")
_DESTINATION_INPUT = {
    PriceDestination.NET_DEBT: "net_debt",
    PriceDestination.WORKING_CAPITAL: "nwc",
}


def _accepted_schedule_inputs(
    findings: list[DiligenceFinding], *, case: ModelCase
) -> dict[str, ModelInputProvenance]:
    """Aggregate accepted net-debt/NWC findings into schedule inputs.

    Only ``accepted`` findings with amounts and source refs count; proposed
    findings never feed the model (plan M9.2 / §3).
    """
    grouped: dict[str, list[DiligenceFinding]] = {}
    for finding in findings:
        name = _DESTINATION_INPUT.get(finding.price_destination)
        if (
            name
            and finding.status is FindingStatus.ACCEPTED
            and finding.amount is not None
            and finding.source_refs
        ):
            grouped.setdefault(name, []).append(finding)
    out: dict[str, ModelInputProvenance] = {}
    for name, items in grouped.items():
        currencies = {f.currency for f in items}
        if len(currencies) != 1 or None in currencies:
            continue  # basis inconsistency: leave missing, check reports it
        out[name] = ModelInputProvenance(
            name=name,
            value=sum(f.amount or 0.0 for f in items),
            currency=items[0].currency,
            period=items[0].period,
            case=case,
            source_kind=SourceKind.DOCUMENT,
            finding_id=str(items[0].id) if len(items) == 1 else None,
            source_refs=[ref for f in items for ref in f.source_refs],
            support_grade=items[0].support_grade,
        )
    return out


def _integrity_checks(
    *,
    inputs: dict[str, ModelInputProvenance],
    model_inputs: ModelInputs,
    context: DiligenceContext,
) -> list[IntegrityCheckResult]:
    checks: list[IntegrityCheckResult] = []
    # Basis consistency: every monetary input shares the context currency.
    currencies = {i.currency for i in inputs.values() if i.currency}
    if context.currency and currencies and currencies != {context.currency}:
        checks.append(
            IntegrityCheckResult(
                check_id="basis_consistency",
                status="fail",
                detail=f"input currencies {sorted(currencies)} != context {context.currency}",
            )
        )
    elif currencies:
        checks.append(
            IntegrityCheckResult(
                check_id="basis_consistency",
                status="pass",
                detail=f"all monetary inputs in {next(iter(currencies))}",
            )
        )
    else:
        checks.append(
            IntegrityCheckResult(
                check_id="basis_consistency",
                status="not_assessed",
                detail="no monetary inputs supplied",
            )
        )
    # Sources = uses, only when a structure was actually supplied.
    if model_inputs.sources or model_inputs.uses:
        total_sources = sum(model_inputs.sources.values())
        total_uses = sum(model_inputs.uses.values())
        ok = abs(total_sources - total_uses) <= max(1.0, abs(total_uses) * 1e-6)
        checks.append(
            IntegrityCheckResult(
                check_id="sources_equals_uses",
                status="pass" if ok else "fail",
                detail="supplied sources/uses structure",
                expected=total_uses,
                actual=total_sources,
            )
        )
        negatives = [k for k, v in {**model_inputs.sources, **model_inputs.uses}.items() if v < 0]
        checks.append(
            IntegrityCheckResult(
                check_id="nonnegative_structure",
                status="fail" if negatives else "pass",
                detail=f"negative lines: {negatives}" if negatives else "no negative lines",
            )
        )
    else:
        checks.append(
            IntegrityCheckResult(
                check_id="sources_equals_uses",
                status="not_assessed",
                detail="no sources/uses structure supplied; models engine balances its own",
            )
        )
    # Minimum cash / revolver: only assessable with both cash inputs.
    cash = inputs.get("cash")
    if model_inputs.minimum_cash is not None and cash is not None and cash.value is not None:
        checks.append(
            IntegrityCheckResult(
                check_id="minimum_cash",
                status="pass" if cash.value >= model_inputs.minimum_cash else "fail",
                detail="opening cash vs stated minimum cash",
                expected=model_inputs.minimum_cash,
                actual=cash.value,
            )
        )
    else:
        checks.append(
            IntegrityCheckResult(
                check_id="minimum_cash",
                status="not_assessed",
                detail="minimum cash and/or opening cash not supplied",
            )
        )
    return checks


def build_model_assessment(
    *,
    adjusted: AdjustedFinancials | None,
    findings: list[DiligenceFinding],
    context: DiligenceContext,
    model_inputs: ModelInputs | None,
    reconciliation: ReconciliationAssessment | None,
    run_id: str,
) -> tuple[ModelAssessment, StageStatus, str, list[OpenItem]]:
    """Map reviewed inputs, gate on reliability, report gaps. No IRR here."""
    mi = model_inputs or ModelInputs()
    case = mi.case
    inputs: dict[str, ModelInputProvenance] = {}

    # Reviewed schedules supplied explicitly win; accepted findings fill gaps.
    for supplied in mi.inputs:
        inputs[supplied.name] = supplied
    for name, derived in _accepted_schedule_inputs(findings, case=case).items():
        inputs.setdefault(name, derived)

    # Adjusted EBITDA: reviewed override, else the adjusted (never reported /
    # seller) figure from AdjustedFinancials, labelled system-derived.
    if "adjusted_ebitda" not in inputs and adjusted is not None:
        ebitda = adjusted.adjusted.ebitda
        if ebitda is not None and context.currency:
            inputs["adjusted_ebitda"] = ModelInputProvenance(
                name="adjusted_ebitda",
                value=ebitda,
                currency=context.currency,
                period=adjusted.reported.period,
                case=case,
                source_kind=SourceKind.SYSTEM,
                source_refs=[
                    DiligenceSourceRef(
                        id=deterministic_id(run_id, "model_input", "adjusted_ebitda"),
                        kind=SourceKind.SYSTEM,
                        label=f"adjusted_financials:{adjusted.run_id}",
                        extraction_method="adjusted_financials_bridge",
                    )
                ],
            )
    if mi.entry_multiple is not None or context.deal_multiple is not None:
        inputs.setdefault(
            "entry_multiple",
            ModelInputProvenance(
                name="entry_multiple",
                value=mi.entry_multiple if mi.entry_multiple is not None else context.deal_multiple,
                case=case,
                source_kind=SourceKind.ASSUMPTION,
                assumption_label=f"{case.value} entry multiple supplied in diligence request",
            ),
        )

    missing: list[str] = []
    if "adjusted_ebitda" not in inputs:
        missing.append("adjusted_ebitda")
    missing.extend(name for name in _REQUIRED_SCHEDULES if name not in inputs)
    if "entry_multiple" not in inputs:
        missing.append("entry_multiple")
    if mi.target_irr_hurdle is None:
        missing.append("target_irr_hurdle")

    reliability = (
        reconciliation.reliability if reconciliation is not None else Reliability.NOT_ASSESSED
    )
    reasons: list[str] = []
    if reliability is Reliability.LOW:
        reasons.append("reconciliation reliability is low; model inputs are not trustworthy")
    elif reliability is Reliability.NOT_ASSESSED:
        reasons.append("reconciliation not assessed; model result would be conditional")
    elif reliability is Reliability.PARTIAL:
        reasons.append("reconciliation reliability is partial; model result is conditional")

    checks = _integrity_checks(inputs=inputs, model_inputs=mi, context=context)
    failed_checks = [c for c in checks if c.status == "fail"]

    open_items: list[OpenItem] = []
    for name in missing:
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "lbo_review", f"missing_{name}"),
                title=f"LBO input missing: {name}",
                why_it_matters=(
                    "Missing model inputs stay missing; seller figures are "
                    "never substituted for diligence/lender inputs"
                ),
                blocking_workstreams=[WorkstreamId.LBO_REVIEW],
            )
        )
    if reliability in (Reliability.LOW, Reliability.NOT_ASSESSED):
        open_items.append(
            OpenItem(
                id=deterministic_id(run_id, "open", "lbo_review", "reliability_gate"),
                title=f"LBO gated by reconciliation reliability: {reliability.value}",
                why_it_matters="; ".join(reasons),
                blocking_workstreams=[WorkstreamId.LBO_REVIEW],
            )
        )

    if "adjusted_ebitda" in missing or reliability is Reliability.LOW or failed_checks:
        status, stage = "blocked", StageStatus.BLOCKED
        reason = (
            "adjusted EBITDA unavailable"
            if "adjusted_ebitda" in missing
            else "reconciliation reliability low"
            if reliability is Reliability.LOW
            else f"integrity check failed: {failed_checks[0].check_id}"
        )
    elif missing or reliability is not Reliability.HIGH:
        status, stage = "partial", StageStatus.PARTIAL
        reason = (
            f"missing inputs: {', '.join(missing)}"
            if missing
            else f"reliability {reliability.value}; conditional"
        )
    else:
        status, stage = "complete", StageStatus.COMPLETE
        reason = "reviewed inputs complete; run models service for IRR/MOIC"

    assessment = ModelAssessment(
        status=status,
        case=case,
        reliability_gate=reliability.value,
        conditional=bool(reasons) or bool(missing),
        conditional_reasons=reasons,
        inputs=[inputs[name] for name in sorted(inputs)],
        missing_inputs=missing,
        integrity_checks=checks,
        target_irr_hurdle=mi.target_irr_hurdle,
        engine="fany_models.lbo.LBOModel (models service)",
    )
    return assessment, stage, reason, open_items


__all__ = ["build_model_assessment"]
