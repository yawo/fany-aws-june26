"""LBO review on the existing model engine (DD Milestone 9).

Wraps :class:`fany_models.lbo.LBOModel` — the only LBO calculator — with a
provenance envelope, integrity checks and reproducible sensitivities.
Calculations are unchanged; supplied diligence inputs only set the engine's
documented parameters, and every default actually used is labelled an
assumption in the returned assessment. Missing diligence inputs stay
visible in ``missing_inputs``; seller figures are never substituted.
"""

from __future__ import annotations

from typing import Any

from fany_config import AdjustedFinancials
from fany_config.diligence import (
    IntegrityCheckResult,
    ModelAssessment,
    ModelInputProvenance,
    ModelInputs,
    SensitivityPoint,
    SourceKind,
)

from fany_models.assumptions import AuditBus
from fany_models.lbo import (
    DEFAULT_DEBT_PCT,
    DEFAULT_DEBT_RATE,
    DEFAULT_ENTRY_MULTIPLE,
    DEFAULT_HOLD,
    LBOModel,
    LBOResult,
)

_REQUIRED = ("adjusted_ebitda", "net_debt", "nwc", "capex", "entry_multiple")


def _engine_kwargs(mi: ModelInputs) -> tuple[dict[str, Any], list[ModelInputProvenance]]:
    """Engine parameters from supplied inputs; defaults labelled assumptions."""
    supplied = {
        "entry_multiple": mi.entry_multiple,
        "debt_pct": mi.debt_pct,
        "debt_rate": mi.debt_rate,
        "growth": mi.growth,
        "hold": mi.hold_years,
        "fees": mi.fees,
    }
    defaults: dict[str, float] = {
        "entry_multiple": DEFAULT_ENTRY_MULTIPLE,
        "debt_pct": DEFAULT_DEBT_PCT,
        "debt_rate": DEFAULT_DEBT_RATE,
        "growth": 0.03,
        "hold": float(DEFAULT_HOLD),
        "fees": 0.0,
    }
    kwargs: dict[str, Any] = {}
    provenance: list[ModelInputProvenance] = []
    for name, value in supplied.items():
        if value is None:
            kwargs[name] = int(defaults[name]) if name == "hold" else defaults[name]
            provenance.append(
                ModelInputProvenance(
                    name=name,
                    value=defaults[name],
                    case=mi.case,
                    source_kind=SourceKind.ASSUMPTION,
                    assumption_label=f"engine default ({mi.case.value} case, not supplied)",
                )
            )
        else:
            kwargs[name] = value
            provenance.append(
                ModelInputProvenance(
                    name=name,
                    value=float(value),
                    case=mi.case,
                    source_kind=SourceKind.ASSUMPTION,
                    assumption_label=f"{mi.case.value} assumption supplied in model review request",
                )
            )
    return kwargs, provenance


def integrity_checks(
    result: LBOResult, *, ebitda: float, entry_multiple: float
) -> list[IntegrityCheckResult]:
    """Deterministic checks over engine output (plan M9.4)."""
    checks: list[IntegrityCheckResult] = []
    for scenario in result.scenarios:
        su = scenario.sources_uses
        checks.append(
            IntegrityCheckResult(
                check_id=f"sources_equals_uses:{scenario.scenario.value}",
                status="pass" if abs(su.total_sources() - su.total_uses()) <= 1.0 else "fail",
                detail="sources and uses balance",
                expected=su.total_uses(),
                actual=su.total_sources(),
            )
        )
        negatives = [
            y.year
            for y in scenario.debt_schedule
            if y.opening_balance < -1e-9 or y.closing_balance < -1e-9 or y.interest < -1e-9
        ]
        checks.append(
            IntegrityCheckResult(
                check_id=f"nonnegative_debt:{scenario.scenario.value}",
                status="fail" if negatives else "pass",
                detail=f"negative debt/interest years: {negatives}"
                if negatives
                else "debt schedule nonnegative",
            )
        )
        # Revolver/minimum-cash behaviour as supported by this engine: debt
        # never draws above opening and sweep never exceeds balance.
        overdrawn = [
            y.year
            for y in scenario.debt_schedule
            if y.cash_sweep > y.opening_balance - y.mandatory_amort + 1e-9
        ]
        checks.append(
            IntegrityCheckResult(
                check_id=f"revolver_sweep:{scenario.scenario.value}",
                status="fail" if overdrawn else "pass",
                detail=f"sweep exceeds balance years: {overdrawn}"
                if overdrawn
                else "sweep within outstanding balance",
            )
        )
    expected_ev = ebitda * entry_multiple
    actual_ev = result.sources_uses.uses.get("purchase_of_equity", 0.0)
    checks.append(
        IntegrityCheckResult(
            check_id="basis_consistency",
            status="pass"
            if abs(expected_ev - actual_ev) <= max(1.0, abs(expected_ev) * 1e-6)
            else "fail",
            detail="entry EV = adjusted EBITDA x entry multiple (same basis)",
            expected=expected_ev,
            actual=actual_ev,
        )
    )
    return checks


def review_lbo(
    af: AdjustedFinancials,
    *,
    run_id: str,
    model_inputs: ModelInputs | dict[str, Any] | None = None,
    reliability_gate: str = "not_assessed",
    audit_bus: AuditBus | None = None,
) -> tuple[LBOResult, ModelAssessment]:
    """Run the existing engine and return result + provenance assessment."""
    mi = (
        ModelInputs.model_validate(model_inputs)
        if isinstance(model_inputs, dict)
        else (model_inputs or ModelInputs())
    )
    kwargs, param_provenance = _engine_kwargs(mi)
    supplied = {i.name: i for i in mi.inputs}
    inputs: list[ModelInputProvenance] = list(mi.inputs)
    ebitda = af.adjusted.ebitda
    if "adjusted_ebitda" not in supplied and ebitda is not None and mi.currency:
        inputs.append(
            ModelInputProvenance(
                name="adjusted_ebitda",
                value=ebitda,
                currency=mi.currency,
                period=af.reported.period,
                case=mi.case,
                source_kind=SourceKind.SYSTEM,
            )
        )
    inputs.extend(p for p in param_provenance if p.name not in supplied)
    missing = [name for name in _REQUIRED if name not in {i.name for i in inputs}]
    if mi.target_irr_hurdle is None:
        missing.append("target_irr_hurdle")

    result = LBOModel(**kwargs).run(af, run_id=run_id, audit_bus=audit_bus)
    checks = integrity_checks(
        result, ebitda=ebitda or 0.0, entry_multiple=float(kwargs["entry_multiple"])
    )
    # Sensitivities: rerun the same engine, one driver at a time.
    sensitivities: list[SensitivityPoint] = []
    for delta in (-1.0, 1.0):
        value = float(kwargs["entry_multiple"]) + delta
        if value <= 0:
            continue
        alt = LBOModel(**{**kwargs, "entry_multiple": value}).run(af, run_id=run_id)
        sensitivities.append(
            SensitivityPoint(
                driver="entry_multiple", driver_value=value, irr=alt.irr, moic=alt.moic
            )
        )
    for delta in (-0.01, 0.01):
        value = float(kwargs["growth"]) + delta
        alt = LBOModel(**{**kwargs, "growth": value}).run(af, run_id=run_id)
        sensitivities.append(
            SensitivityPoint(driver="growth", driver_value=value, irr=alt.irr, moic=alt.moic)
        )

    failed = [c for c in checks if c.status == "fail"]
    conditional = reliability_gate != "high" or bool(missing)
    assessment = ModelAssessment(
        status="blocked" if failed else ("partial" if conditional else "complete"),
        case=mi.case,
        reliability_gate=reliability_gate,
        conditional=conditional,
        conditional_reasons=(
            [f"reliability gate: {reliability_gate}"] if reliability_gate != "high" else []
        )
        + ([f"missing inputs: {', '.join(missing)}"] if missing else []),
        inputs=inputs,
        missing_inputs=missing,
        integrity_checks=checks,
        sensitivities=sensitivities,
        target_irr_hurdle=mi.target_irr_hurdle,
        hurdle_met=(result.irr >= mi.target_irr_hurdle)
        if mi.target_irr_hurdle is not None
        else None,
        irr=result.irr,
        moic=result.moic,
        engine="fany_models.lbo.LBOModel",
    )
    return result, assessment


__all__ = ["integrity_checks", "review_lbo"]
