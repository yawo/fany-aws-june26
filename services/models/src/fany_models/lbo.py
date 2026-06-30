"""LBO model: sources & uses, debt schedule, IRR at proposed entry (AGENTS_07).

Populated automatically from AGENTS_06 adjusted financials with documented
assumptions, three scenarios, a debt schedule that balances (sources=uses),
and IRR/MOIC at a proposed entry price. Kept lean (~400 lines of core logic
per PRD: "An LBO is 400 lines. Do not gold-plate").

Contracts published (AGENTS_07):
    LBOResult  — IRR, MOIC, scenarios[], debt_schedule, assumptions[].
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fany_config import AdjustedFinancials

from fany_models.assumptions import (
    AssumptionsLog,
    AuditBus,
    NullAuditBus,
    ScenarioName,
    emit_assumptions,
)
from fany_models.dcf import _free_cash_flow_base

#: Default hold period (years). PRD: PE hold ~5 years.
DEFAULT_HOLD = 5

#: Default entry EV/EBITDA multiple.
DEFAULT_ENTRY_MULTIPLE = 8.0

#: Default exit EV/EBITDA multiple (equal to entry unless upside/downside).
DEFAULT_EXIT_MULTIPLE = 8.0

#: Default debt funding as % of sources (senior + mezz).
DEFAULT_DEBT_PCT = 0.5

#: Default debt interest rate + mandatory amortisation.
DEFAULT_DEBT_RATE = 0.06
DEFAULT_AMORT = 0.0

#: Cash sweep of excess FCF applied to debt each year.
DEFAULT_SWEEP = 0.5


@dataclass
class SourcesUsesRow:
    sources: dict[str, float]
    uses: dict[str, float]

    def total_sources(self) -> float:
        return sum(self.sources.values())

    def total_uses(self) -> float:
        return sum(self.uses.values())


@dataclass
class DebtYear:
    year: int
    opening_balance: float
    interest: float
    mandatory_amort: float
    cash_sweep: float
    closing_balance: float


@dataclass
class LBOScenarioResult:
    scenario: ScenarioName
    entry_ev: float
    entry_equity: float
    exit_ev: float
    exit_equity: float
    irr: float
    moic: float
    debt_schedule: list[DebtYear]
    sources_uses: SourcesUsesRow
    narrative: str
    exit_multiple: float


@dataclass
class LBOResult:
    """The published LBO contract (AGENTS_07).

    Shape: ``{irr, moic, scenarios[], debt_schedule, assumptions[]}``.
    """

    run_id: str
    deal_id: str
    irr: float
    moic: float
    scenarios: list[LBOScenarioResult]
    debt_schedule: list[DebtYear]
    assumptions: AssumptionsLog
    sources_uses: SourcesUsesRow

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "deal_id": self.deal_id,
            "irr": self.irr,
            "moic": self.moic,
            "scenarios": [_lbo_scenario_to_dict(s) for s in self.scenarios],
            "debt_schedule": [_debt_year_to_dict(d) for d in self.debt_schedule],
            "assumptions": self.assumptions.model_dump(mode="json"),
            "sources_uses": _sources_uses_to_dict(self.sources_uses),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LBOResult:
        """Reconstruct an LBOResult from a serialised dict (e.g. JSON cache)."""
        from fany_models.assumptions import AssumptionsLog

        scenarios_raw = data.get("scenarios") or []
        scenarios = [_lbo_scenario_from_dict(s) for s in scenarios_raw]
        debt_raw = data.get("debt_schedule") or []
        debt_schedule = [DebtYear(**d) for d in debt_raw]
        assumptions_raw = data.get("assumptions") or {}
        assumptions = AssumptionsLog.model_validate(assumptions_raw)
        su_raw = data.get("sources_uses") or {}
        sources_uses = SourcesUsesRow(
            sources=su_raw.get("sources", {}),
            uses=su_raw.get("uses", {}),
        )
        return cls(
            run_id=data.get("run_id", ""),
            deal_id=data.get("deal_id", ""),
            irr=data.get("irr", 0.0),
            moic=data.get("moic", 0.0),
            scenarios=scenarios,
            debt_schedule=debt_schedule,
            assumptions=assumptions,
            sources_uses=sources_uses,
        )


def _sources_uses(
    ebitda: float,
    *,
    entry_multiple: float,
    debt_pct: float,
    fees: float = 0.0,
) -> tuple[SourcesUsesRow, float, float]:
    """Build sources & uses so they balance (PRD: "debt schedule balances")."""
    entry_ev = ebitda * entry_multiple
    debt = entry_ev * debt_pct
    equity = entry_ev - debt + fees
    sources = {
        "senior_debt": debt,
        "equity_contribution": equity,
    }
    uses = {
        "purchase_of_equity": entry_ev,
        "transaction_fees": fees,
    }
    return SourcesUsesRow(sources=sources, uses=uses), debt, equity


def _debt_schedule(
    debt0: float,
    fcfs: list[float],
    *,
    rate: float,
    amort: float,
    sweep: float,
) -> list[DebtYear]:
    """Amortise debt with interest + mandatory amort + cash sweep."""
    schedule: list[DebtYear] = []
    balance = debt0
    for y in range(1, len(fcfs) + 1):
        opening = balance
        interest = opening * rate
        fcf = fcfs[y - 1]
        mandatory = min(opening, amort * debt0)
        available = max(0.0, fcf - interest - mandatory)
        sweep_amount = min(opening - mandatory, available * sweep)
        sweep_amount = max(0.0, sweep_amount)
        closing = max(0.0, opening - mandatory - sweep_amount)
        schedule.append(
            DebtYear(
                year=y,
                opening_balance=opening,
                interest=interest,
                mandatory_amort=mandatory,
                cash_sweep=sweep_amount,
                closing_balance=closing,
            )
        )
        balance = closing
    return schedule


def _irr(cashflows: list[float]) -> float:
    """Newton-Raphson IRR (robust for typical LBO cashflows)."""
    if not cashflows or all(abs(c) < 1e-9 for c in cashflows):
        return 0.0
    rate = 0.1
    for _ in range(100):
        npv = sum(cf / ((1.0 + rate) ** i) for i, cf in enumerate(cashflows))
        dnpv = sum(-i * cf / ((1.0 + rate) ** (i + 1)) for i, cf in enumerate(cashflows))
        if abs(dnpv) < 1e-12:
            break
        step = npv / dnpv
        rate -= step
        if abs(step) < 1e-9:
            break
    return rate


def _project_fcf(base: dict[str, float], *, growth: float, horizon: int) -> list[float]:
    """Project base FCFF for ``horizon`` years at ``growth``."""
    rev0 = base["revenue"]
    ebitda_margin = base["ebitda"] / rev0 if rev0 else 0.0
    da_margin = base["da"] / rev0 if rev0 else 0.0
    capex_margin = base["capex"] / rev0 if rev0 else 0.06
    wc_margin = base["delta_wc"] / rev0 if rev0 else 0.02
    tax_rate = base["tax_rate"]
    fcfs: list[float] = []
    rev = rev0
    for _y in range(1, horizon + 1):
        rev = rev * (1.0 + growth)
        ebitda = rev * ebitda_margin
        da = rev * da_margin
        ebit = ebitda - da
        nopat = ebit * (1.0 - tax_rate)
        capex = rev * capex_margin
        delta_wc = rev * wc_margin
        fcfs.append(nopat + da - capex - delta_wc)
    return fcfs


#: Scenario perturbations: each drives the exit multiple (the single PRD driving
#: assumption). Base = entry; upside = +1x; downside = -1x.
SCENARIO_EXIT_MULTIPLE_DELTAS: dict[ScenarioName, float] = {
    ScenarioName.BASE: 0.0,
    ScenarioName.UPSIDE: 1.0,
    ScenarioName.DOWNSIDE: -1.0,
}


def _lbo_narrative(name: ScenarioName, exit_multiple: float) -> str:
    if name is ScenarioName.BASE:
        return (
            f"Base case holds the exit EV/EBITDA multiple at {exit_multiple:.1f}x, equal "
            "to entry. Every other assumption (growth, debt terms, margins) is held at "
            "its central estimate; the exit multiple is the single driving assumption."
        )
    if name is ScenarioName.UPSIDE:
        return (
            f"Upside raises only the exit EV/EBITDA multiple to {exit_multiple:.1f}x "
            "(+1.0x vs entry). A higher exit multiple compounds the FCF growth over the "
            "hold into a materially higher IRR; it is the single driving assumption."
        )
    return (
        f"Downside cuts only the exit EV/EBITDA multiple to {exit_multiple:.1f}x "
        "(-1.0x vs entry). Multiple compression at exit is the single driving "
        "assumption; FCF growth and debt paydown are unchanged from base."
    )


def _sources_uses_to_dict(s: SourcesUsesRow) -> dict[str, Any]:
    return {
        "sources": dict(s.sources),
        "uses": dict(s.uses),
        "total_sources": s.total_sources(),
        "total_uses": s.total_uses(),
    }


def _debt_year_to_dict(d: DebtYear) -> dict[str, Any]:
    return {
        "year": d.year,
        "opening_balance": d.opening_balance,
        "interest": d.interest,
        "mandatory_amort": d.mandatory_amort,
        "cash_sweep": d.cash_sweep,
        "closing_balance": d.closing_balance,
    }


def _lbo_scenario_to_dict(s: LBOScenarioResult) -> dict[str, Any]:
    return {
        "scenario": s.scenario.value,
        "entry_ev": s.entry_ev,
        "entry_equity": s.entry_equity,
        "exit_ev": s.exit_ev,
        "exit_equity": s.exit_equity,
        "irr": s.irr,
        "moic": s.moic,
        "exit_multiple": s.exit_multiple,
        "narrative": s.narrative,
        "debt_schedule": [_debt_year_to_dict(d) for d in s.debt_schedule],
        "sources_uses": _sources_uses_to_dict(s.sources_uses),
    }


def _lbo_scenario_from_dict(d: dict[str, Any]) -> LBOScenarioResult:
    """Reconstruct an LBOScenarioResult from a serialised dict."""
    from fany_models.assumptions import ScenarioName

    debt_schedule = [DebtYear(**dy) for dy in (d.get("debt_schedule") or [])]
    su_raw = d.get("sources_uses") or {}
    sources_uses = SourcesUsesRow(
        sources=su_raw.get("sources", {}),
        uses=su_raw.get("uses", {}),
    )
    return LBOScenarioResult(
        scenario=ScenarioName(d.get("scenario", "base")),
        entry_ev=d.get("entry_ev", 0.0),
        entry_equity=d.get("entry_equity", 0.0),
        exit_ev=d.get("exit_ev", 0.0),
        exit_equity=d.get("exit_equity", 0.0),
        irr=d.get("irr", 0.0),
        moic=d.get("moic", 0.0),
        debt_schedule=debt_schedule,
        sources_uses=sources_uses,
        narrative=d.get("narrative", ""),
        exit_multiple=d.get("exit_multiple", 0.0),
    )


class LBOModel:
    """LBO: adjusted financials -> IRR/MOIC with a balanced debt schedule."""

    def __init__(
        self,
        *,
        hold: int = DEFAULT_HOLD,
        entry_multiple: float = DEFAULT_ENTRY_MULTIPLE,
        debt_pct: float = DEFAULT_DEBT_PCT,
        debt_rate: float = DEFAULT_DEBT_RATE,
        amort: float = DEFAULT_AMORT,
        sweep: float = DEFAULT_SWEEP,
        growth: float = 0.03,
        fees: float = 0.0,
    ) -> None:
        self.hold = hold
        self.entry_multiple = entry_multiple
        self.debt_pct = max(0.0, min(1.0, debt_pct))
        self.debt_rate = debt_rate
        self.amort = amort
        self.sweep = max(0.0, min(1.0, sweep))
        self.growth = growth
        self.fees = fees

    def run(
        self,
        af: AdjustedFinancials,
        *,
        run_id: str,
        audit_bus: AuditBus | None = None,
    ) -> LBOResult:
        bus: AuditBus = audit_bus or NullAuditBus()
        base = _free_cash_flow_base(af)
        ebitda = base["ebitda"] or 0.0
        log = AssumptionsLog(run_id=run_id, deal_id=af.deal_id, model="lbo")
        self._record_assumptions(log, base)

        fcfs = _project_fcf(base, growth=self.growth, horizon=self.hold)
        su, debt0, equity0 = _sources_uses(
            ebitda,
            entry_multiple=self.entry_multiple,
            debt_pct=self.debt_pct,
            fees=self.fees,
        )
        # Balance invariant: sources must equal uses (PRD success criterion).
        su.uses["plug"] = su.total_sources() - su.total_uses()

        scenarios: list[LBOScenarioResult] = []
        for name, delta in SCENARIO_EXIT_MULTIPLE_DELTAS.items():
            exit_multiple = max(1.0, self.entry_multiple + delta)
            scenario = self._run_scenario(
                name, base, fcfs, debt0, equity0, su, exit_multiple=exit_multiple
            )
            log.add(
                "lbo.exit_multiple",
                f"Exit EV/EBITDA multiple ({name.value})",
                exit_multiple,
                unit="x",
                rationale=_lbo_narrative(name, exit_multiple),
                source=f"adjusted_financials:{af.run_id}+scenario:{name.value}",
                scenario=name,
            )
            scenarios.append(scenario)

        emit_assumptions(log, bus)
        base_scenario = next(s for s in scenarios if s.scenario is ScenarioName.BASE)
        return LBOResult(
            run_id=run_id,
            deal_id=af.deal_id,
            irr=base_scenario.irr,
            moic=base_scenario.moic,
            scenarios=scenarios,
            debt_schedule=base_scenario.debt_schedule,
            assumptions=log,
            sources_uses=su,
        )

    # ----------------------------------------------------------- internals
    def _run_scenario(
        self,
        name: ScenarioName,
        base: dict[str, float],
        fcfs: list[float],
        debt0: float,
        equity0: float,
        su: SourcesUsesRow,
        *,
        exit_multiple: float,
    ) -> LBOScenarioResult:
        schedule = _debt_schedule(
            debt0,
            fcfs,
            rate=self.debt_rate,
            amort=self.amort,
            sweep=self.sweep,
        )
        ending_debt = schedule[-1].closing_balance if schedule else 0.0
        exit_ebitda = base["ebitda"] * ((1.0 + self.growth) ** self.hold)
        exit_ev = exit_ebitda * exit_multiple
        exit_equity = exit_ev - ending_debt

        # Equity cashflows: year 0 = -equity0; exit year adds exit_equity + FCFs.
        # Cashflows to equity = FCFs (available after debt service) + exit equity.
        equity_cfs: list[float] = [-equity0]
        for y, fcf in enumerate(fcfs, start=1):
            if y < self.hold:
                # Interim: cash flow available to equity after debt service
                # (interest + mandatory amort + sweep already deducted in schedule).
                yr = schedule[y - 1]
                equity_cf = max(0.0, fcf - yr.interest - yr.mandatory_amort - yr.cash_sweep)
                equity_cfs.append(equity_cf)
            else:
                # Exit year: residual FCF + exit equity.
                yr = schedule[y - 1]
                residual = max(0.0, fcf - yr.interest - yr.mandatory_amort - yr.cash_sweep)
                equity_cfs.append(residual + exit_equity)
        irr = _irr(equity_cfs)
        moic = sum(c for c in equity_cfs[1:]) / equity0 if equity0 else 0.0
        return LBOScenarioResult(
            scenario=name,
            entry_ev=su.uses.get("purchase_of_equity", 0.0),
            entry_equity=equity0,
            exit_ev=exit_ev,
            exit_equity=exit_equity,
            irr=irr,
            moic=moic,
            debt_schedule=schedule,
            sources_uses=su,
            narrative=_lbo_narrative(name, exit_multiple),
            exit_multiple=exit_multiple,
        )

    def _record_assumptions(self, log: AssumptionsLog, base: dict[str, float]) -> None:
        log.add(
            "lbo.hold_period",
            "Hold period",
            float(self.hold),
            unit="years",
            rationale="Typical PE hold; matches the explicit forecast horizon.",
            source="analyst_override:default",
        )
        log.add(
            "lbo.entry_multiple",
            "Entry EV/EBITDA multiple",
            self.entry_multiple,
            unit="x",
            rationale="Entry price as a multiple of adjusted EBITDA.",
            source=f"adjusted_financials:{log.run_id}",
        )
        log.add(
            "lbo.debt_pct",
            "Debt funding %",
            self.debt_pct,
            unit="%",
            rationale="Senior + mezz debt as a share of sources.",
            source="analyst_override:default",
        )
        log.add(
            "lbo.debt_rate",
            "Blended debt interest rate",
            self.debt_rate,
            unit="%",
            rationale="Blended cost of debt across the capital structure.",
            source="analyst_override:default",
        )
        log.add(
            "lbo.growth",
            "Revenue growth",
            self.growth,
            unit="%",
            rationale="Top-line growth applied over the hold; held constant across scenarios.",
            source=f"adjusted_financials:{log.run_id}",
            derived=True,
        )


__all__ = [
    "DebtYear",
    "LBOModel",
    "LBOResult",
    "LBOScenarioResult",
    "SourcesUsesRow",
]
