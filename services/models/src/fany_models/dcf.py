"""DCF model: free cash-flow projection from adjusted financials (AGENTS_07).

Populated automatically from AGENTS_06 adjusted financials with documented
assumptions, three scenarios, WACC from a Damodaran snapshot, terminal value,
and a sensitivity grid on growth/discount. Kept lean (~200 lines of core
logic per PRD: "A clean DCF in Python is 200 lines. Do not gold-plate").

Contracts published (AGENTS_07):
    DCFResult   — equity value, enterprise value, WACC + components, scenarios,
                  assumptions, sensitivity.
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
from fany_models.damodaran_loader import DamodaranLoader, WaccComponents

#: Default projection horizon (years). PRD: a defensible horizon, not 50y of false precision.
DEFAULT_HORIZON = 5

#: Default FCF growth + terminal growth assumptions when adjusted financials lack them.
DEFAULT_GROWTH = 0.03
DEFAULT_TERMINAL_GROWTH = 0.02

#: Sensitivity grid ranges (± around the driving assumption).
SENSITIVITY_GROWTH_PCTS = (-0.02, -0.01, 0.0, 0.01, 0.02)
SENSITIVITY_WACC_PCTS = (-0.01, -0.005, 0.0, 0.005, 0.01)


@dataclass
class FCFFYear:
    year: int
    revenue: float
    ebitda: float
    ebit: float
    nopat: float
    capex: float
    delta_wc: float
    fcff: float


def _line_value(af: AdjustedFinancials, canonical: str | set[str]) -> float:
    """Magnitude of the headline-period adjusted line items with ``canonical``.

    One period only (never several years summed); magnitudes because costs and
    cash outflows are stored negative (fany_config.financials sign convention).
    """
    from fany_config.financials import in_period

    canon = {canonical} if isinstance(canonical, str) else set(canonical)
    items = in_period(af.adjusted.line_items, af.adjusted.period)
    return sum(
        abs(float(v))
        for li in items
        if li.get("canonical_ifrs") in canon and isinstance(v := li.get("value"), int | float)
    )


def _free_cash_flow_base(af: AdjustedFinancials) -> dict[str, float]:
    """Extract the base-year operating inputs from adjusted financials.

    EBITDA and revenue are the adjusted headline figures (fany_config.financials);
    D&A, capex and net debt come from the same period's line items, else
    defaults (PRD: "clearly label inputs derived vs reported").
    """
    from fany_config.financials import EBIT_CANONICALS, REVENUE_CANONICALS

    ebitda = af.adjusted.ebitda
    if ebitda is None:
        ebitda = _line_value(af, set(EBIT_CANONICALS))
    revenue = af.adjusted.revenue
    if revenue is None:
        revenue = _line_value(af, set(REVENUE_CANONICALS))
    # P&L D&A, falling back to the cash-flow add-back (never both).
    da = _line_value(af, "DepreciationAndAmortisation") or _line_value(
        af, "DepreciationCashFlowAdjustment"
    )
    capex = _line_value(af, {"CapitalExpenditure"})
    # P3-1: remember whether capex was reported *before* applying the default,
    # so the assumption log labels a defaulted capex as derived (not reported).
    capex_defaulted = capex == 0.0
    if capex_defaulted:
        capex = 0.06 * revenue if revenue else 0.0
    tax_rate = 0.25  # EU mid-market blended rate; assumption records it.
    # Net debt = financial debt - cash, from the same period's balance sheet.
    total_debt = _line_value(
        af,
        {
            "NonCurrentBankLoans",
            "CurrentBankLoans",
            "NonCurrentBondsAndLiabilities",
            "CurrentBondsAndLiabilities",
        },
    )
    cash = _line_value(af, {"CashAndCashEquivalents"})
    net_debt = total_debt - cash
    return {
        "revenue": revenue,
        "ebitda": ebitda,
        "da": da,
        "ebit": ebitda - da,
        "capex": capex,
        "tax_rate": tax_rate,
        "delta_wc": 0.02 * revenue if revenue else 0.0,
        "net_debt": net_debt,
        "capex_defaulted": 1.0 if capex_defaulted else 0.0,
    }


def _project(
    base: dict[str, float],
    *,
    growth: float,
    terminal_growth: float,
    horizon: int,
) -> list[FCFFYear]:
    """Project FCFF for ``horizon`` years at ``growth``; capex/wc scale with revenue."""
    rev0 = base["revenue"]
    ebitda_margin = base["ebitda"] / rev0 if rev0 else 0.0
    da_margin = base["da"] / rev0 if rev0 else 0.0
    capex_margin = base["capex"] / rev0 if rev0 else 0.06
    wc_margin = base["delta_wc"] / rev0 if rev0 else 0.02
    tax_rate = base["tax_rate"]
    years: list[FCFFYear] = []
    rev = rev0
    for y in range(1, horizon + 1):
        rev = rev * (1.0 + growth)
        ebitda = rev * ebitda_margin
        da = rev * da_margin
        ebit = ebitda - da
        nopat = ebit * (1.0 - tax_rate)
        capex = rev * capex_margin
        delta_wc = rev * wc_margin
        fcff = nopat + da - capex - delta_wc
        years.append(FCFFYear(y, rev, ebitda, ebit, nopat, capex, delta_wc, fcff))
    return years


def _terminal_value(last_fcff: float, *, wacc: float, terminal_growth: float) -> float:
    """Gordon growth terminal value at the end of the explicit horizon.

    Returns 0.0 with a logged warning when wacc <= terminal_growth (the Gordon
    growth model is undefined at this boundary).
    """
    denom = wacc - terminal_growth
    if denom <= 0:
        import logging

        logging.getLogger("fany_models.dcf").warning(
            "terminal value undefined: wacc=%.4f <= terminal_growth=%.4f",
            wacc,
            terminal_growth,
        )
        return 0.0
    return last_fcff * (1.0 + terminal_growth) / denom


def _discount(value: float, wacc: float, year: int) -> float:
    return value / ((1.0 + wacc) ** year)


@dataclass
class DCFScenarioResult:
    scenario: ScenarioName
    enterprise_value: float
    equity_value: float
    wacc: float
    growth: float
    terminal_growth: float
    fcff_years: list[FCFFYear]
    terminal_value: float
    narrative: str


@dataclass
class DCFResult:
    """The published DCF contract (AGENTS_07).

    Shape: ``{equity_value, enterprise_value, wacc, components, scenarios[],
    assumptions[]}``.
    """

    run_id: str
    deal_id: str
    equity_value: float
    enterprise_value: float
    wacc: float
    components: WaccComponents
    scenarios: list[DCFScenarioResult]
    assumptions: AssumptionsLog
    sensitivity: list[dict[str, Any]]
    snapshot_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "deal_id": self.deal_id,
            "equity_value": self.equity_value,
            "enterprise_value": self.enterprise_value,
            "wacc": self.wacc,
            "components": _components_to_dict(self.components),
            "scenarios": [_scenario_to_dict(s) for s in self.scenarios],
            "assumptions": self.assumptions.model_dump(mode="json"),
            "sensitivity": self.sensitivity,
            "snapshot_version": self.snapshot_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DCFResult:
        """Reconstruct a DCFResult from a serialised dict (e.g. JSON cache)."""
        from fany_models.assumptions import AssumptionsLog
        from fany_models.damodaran_loader import WaccComponents

        comp_raw = data.get("components") or {}
        components = WaccComponents(
            risk_free_rate=comp_raw.get("risk_free_rate", 0.0),
            equity_risk_premium=comp_raw.get("equity_risk_premium", 0.0),
            beta=comp_raw.get("beta", 0.0),
            snapshot_version=comp_raw.get("snapshot_version", ""),
            country=comp_raw.get("country", ""),
            region=comp_raw.get("region", ""),
            sector=comp_raw.get("sector", ""),
        )
        scenarios_raw = data.get("scenarios") or []
        scenarios = [_scenario_from_dict(s) for s in scenarios_raw]
        assumptions_raw = data.get("assumptions") or {}
        assumptions = AssumptionsLog.model_validate(assumptions_raw)
        return cls(
            run_id=data.get("run_id", ""),
            deal_id=data.get("deal_id", ""),
            equity_value=data.get("equity_value", 0.0),
            enterprise_value=data.get("enterprise_value", 0.0),
            wacc=data.get("wacc", 0.0),
            components=components,
            scenarios=scenarios,
            assumptions=assumptions,
            sensitivity=data.get("sensitivity", []),
            snapshot_version=data.get("snapshot_version", ""),
        )


def _components_to_dict(c: WaccComponents) -> dict[str, Any]:
    return {
        "risk_free_rate": c.risk_free_rate,
        "equity_risk_premium": c.equity_risk_premium,
        "beta": c.beta,
        "cost_of_equity": c.cost_of_equity,
        "snapshot_version": c.snapshot_version,
        "country": c.country,
        "region": c.region,
        "sector": c.sector,
    }


def _scenario_to_dict(s: DCFScenarioResult) -> dict[str, Any]:
    return {
        "scenario": s.scenario.value,
        "enterprise_value": s.enterprise_value,
        "equity_value": s.equity_value,
        "wacc": s.wacc,
        "growth": s.growth,
        "terminal_growth": s.terminal_growth,
        "fcff_years": [y.__dict__ for y in s.fcff_years],
        "terminal_value": s.terminal_value,
        "narrative": s.narrative,
    }


def _scenario_from_dict(d: dict[str, Any]) -> DCFScenarioResult:
    """Reconstruct a DCFScenarioResult from a serialised dict."""
    from fany_models.assumptions import ScenarioName

    fcff_years = [FCFFYear(**y) for y in (d.get("fcff_years") or [])]
    return DCFScenarioResult(
        scenario=ScenarioName(d.get("scenario", "base")),
        enterprise_value=d.get("enterprise_value", 0.0),
        equity_value=d.get("equity_value", 0.0),
        wacc=d.get("wacc", 0.0),
        growth=d.get("growth", 0.0),
        terminal_growth=d.get("terminal_growth", 0.0),
        fcff_years=fcff_years,
        terminal_value=d.get("terminal_value", 0.0),
        narrative=d.get("narrative", ""),
    )


#: Scenario perturbations (PRD: "each scenario has one paragraph explaining the
#: single assumption that drives it"). Base uses the central growth; upside/
#: downside perturb the *growth* assumption only.
SCENARIO_GROWTH_DELTAS: dict[ScenarioName, float] = {
    ScenarioName.BASE: 0.0,
    ScenarioName.UPSIDE: 0.02,
    ScenarioName.DOWNSIDE: -0.02,
}


def _scenario_narrative(name: ScenarioName, growth: float) -> str:
    if name is ScenarioName.BASE:
        return (
            f"Base case projects revenue growth at {growth:.1%} per year, the central "
            "growth estimate implied by the adjusted financials and sector outlook. "
            "WACC is derived from the cited Damodaran snapshot (risk-free rate, ERP, "
            "sector beta); growth is the single driving assumption for this scenario."
        )
    if name is ScenarioName.UPSIDE:
        return (
            f"Upside holds every assumption at base except revenue growth, raised by "
            f"+2pp to {growth:.1%}. Growth is the single driving assumption: a faster "
            "top-line ramp lifts every FCFF year and the terminal value in lockstep."
        )
    return (
        f"Downside holds every assumption at base except revenue growth, cut by 2pp "
        f"to {growth:.1%}. Growth is the single driving assumption; a slower top-line "
        "ramp lowers FCFF and shrinks the terminal value straight to equity value."
    )


class DCFModel:
    """DCF: adjusted financials -> equity value with documented assumptions."""

    def __init__(
        self,
        loader: DamodaranLoader | None = None,
        *,
        horizon: int = DEFAULT_HORIZON,
        growth: float = DEFAULT_GROWTH,
        terminal_growth: float = DEFAULT_TERMINAL_GROWTH,
        cost_of_debt: float = 0.05,
        debt_weight: float = 0.0,
        country: str = "Germany",
        region: str = "Europe",
        sector: str = "Technology",
    ) -> None:
        self.loader = loader or DamodaranLoader()
        self.horizon = horizon
        self.growth = growth
        self.terminal_growth = terminal_growth
        self.cost_of_debt = cost_of_debt
        self.debt_weight = max(0.0, min(1.0, debt_weight))
        self.country = country
        self.region = region
        self.sector = sector

    def run(
        self,
        af: AdjustedFinancials,
        *,
        run_id: str,
        audit_bus: AuditBus | None = None,
    ) -> DCFResult:
        bus: AuditBus = audit_bus or NullAuditBus()
        snapshot = self.loader.load_snapshot()
        comp = self.loader.wacc_components(
            snapshot, country=self.country, region=self.region, sector=self.sector
        )
        log = AssumptionsLog(
            run_id=run_id,
            deal_id=af.deal_id,
            model="dcf",
            snapshot_version=snapshot.version,
        )
        base = _free_cash_flow_base(af)
        self._record_assumptions(log, comp, base)
        wacc = self._wacc(comp)

        scenarios: list[DCFScenarioResult] = []
        for name, delta in SCENARIO_GROWTH_DELTAS.items():
            growth = self.growth + delta
            scenario = self._run_scenario(name, base, comp, wacc, growth=growth)
            # Record scenario-specific growth assumption.
            log.add(
                "dcf.revenue_growth",
                f"Revenue growth ({name.value})",
                growth,
                unit="%",
                rationale=_scenario_narrative(name, growth),
                source=f"adjusted_financials:{af.run_id}+scenario:{name.value}",
                derived=True,
                scenario=name,
                snapshot_version=snapshot.version,
            )
            scenarios.append(scenario)

        sensitivity = self._sensitivity(base, comp)
        emit_assumptions(log, bus)
        base_scenario = next(s for s in scenarios if s.scenario is ScenarioName.BASE)
        return DCFResult(
            run_id=run_id,
            deal_id=af.deal_id,
            equity_value=base_scenario.equity_value,
            enterprise_value=base_scenario.enterprise_value,
            wacc=base_scenario.wacc,
            components=comp,
            scenarios=scenarios,
            assumptions=log,
            sensitivity=sensitivity,
            snapshot_version=snapshot.version,
        )

    # ----------------------------------------------------------- internals
    def _wacc(self, comp: WaccComponents) -> float:
        cost_of_equity = comp.cost_of_equity
        if self.debt_weight <= 0.0:
            return cost_of_equity
        tax_shield = 1.0 - 0.25
        return (
            self.debt_weight * self.cost_of_debt * tax_shield
            + (1.0 - self.debt_weight) * cost_of_equity
        )

    def _run_scenario(
        self,
        name: ScenarioName,
        base: dict[str, float],
        comp: WaccComponents,
        wacc: float,
        *,
        growth: float,
    ) -> DCFScenarioResult:
        years = _project(
            base, growth=growth, terminal_growth=self.terminal_growth, horizon=self.horizon
        )
        pv_fcff = sum(_discount(y.fcff, wacc, y.year) for y in years)
        last = years[-1].fcff
        tv = _terminal_value(last, wacc=wacc, terminal_growth=self.terminal_growth)
        pv_tv = _discount(tv, wacc, self.horizon)
        ev = pv_fcff + pv_tv
        net_debt = self._net_debt(base)
        equity = ev - net_debt
        return DCFScenarioResult(
            scenario=name,
            enterprise_value=ev,
            equity_value=equity,
            wacc=wacc,
            growth=growth,
            terminal_growth=self.terminal_growth,
            fcff_years=years,
            terminal_value=tv,
            narrative=_scenario_narrative(name, growth),
        )

    def _net_debt(self, base: dict[str, float]) -> float:
        return base.get("net_debt", 0.0)

    def _sensitivity(self, base: dict[str, float], comp: WaccComponents) -> list[dict[str, Any]]:
        """±10% grid on growth + discount (PRD sensitivity sanity test)."""
        rows: list[dict[str, Any]] = []
        for g_delta in SENSITIVITY_GROWTH_PCTS:
            growth = max(0.0, self.growth + g_delta)
            for w_delta in SENSITIVITY_WACC_PCTS:
                wacc = max(0.01, self._wacc(comp) + w_delta)
                years = _project(
                    base, growth=growth, terminal_growth=self.terminal_growth, horizon=self.horizon
                )
                pv_fcff = sum(_discount(y.fcff, wacc, y.year) for y in years)
                tv = _terminal_value(
                    years[-1].fcff, wacc=wacc, terminal_growth=self.terminal_growth
                )
                # ponytail: flag cells where Gordon growth model is undefined
                bounded = wacc <= self.terminal_growth
                ev = pv_fcff + _discount(tv, wacc, self.horizon)
                cell: dict[str, Any] = {
                    "growth": growth,
                    "wacc": wacc,
                    "enterprise_value": ev,
                    "equity_value": ev - base.get("net_debt", 0.0),
                }
                if bounded:
                    cell["warning"] = "wacc<=terminal_growth: terminal value undefined"
                rows.append(cell)
        return rows

    def _record_assumptions(
        self, log: AssumptionsLog, comp: WaccComponents, base: dict[str, float]
    ) -> None:
        log.add(
            "wacc.risk_free_rate",
            "Risk-free rate",
            comp.risk_free_rate,
            unit="%",
            rationale=f"{comp.country} 10y sovereign yield from Damodaran.",
            source=f"damodaran:{comp.snapshot_version}",
            snapshot_version=comp.snapshot_version,
        )
        log.add(
            "wacc.equity_risk_premium",
            "Equity risk premium",
            comp.equity_risk_premium,
            unit="%",
            rationale=f"{comp.region} implied ERP from Damodaran.",
            source=f"damodaran:{comp.snapshot_version}",
            snapshot_version=comp.snapshot_version,
        )
        log.add(
            "wacc.beta",
            "Sector beta (unlevered)",
            comp.beta,
            rationale=f"{comp.sector} unlevered beta from Damodaran.",
            source=f"damodaran:{comp.snapshot_version}",
            snapshot_version=comp.snapshot_version,
        )
        log.add(
            "dcf.horizon",
            "Explicit forecast horizon",
            float(self.horizon),
            unit="years",
            rationale="Defensible horizon; avoids false precision beyond the visibility of the adjusted financials.",
            source="analyst_override:default",
        )
        log.add(
            "dcf.terminal_growth",
            "Terminal growth rate",
            self.terminal_growth,
            unit="%",
            rationale="Long-run GDP-adjacent perpetuity growth.",
            source="analyst_override:default",
        )
        log.add(
            "dcf.tax_rate",
            "Blended tax rate",
            base["tax_rate"],
            unit="%",
            rationale="EU mid-market blended corporate tax rate.",
            source="analyst_override:default",
            derived=True,
        )
        if not base["da"]:
            log.add(
                "dcf.da",
                "Depreciation & amortisation",
                base["da"],
                rationale="D&A not reported in adjusted financials; derived as 0 (no add-back).",
                source=f"adjusted_financials:{log.run_id}",
                derived=True,
            )
        log.add(
            "dcf.capex",
            "Capital expenditure (base year)",
            base["capex"],
            rationale="Capex reported in cash flows; defaulted to 6% of revenue when absent.",
            source=f"adjusted_financials:{log.run_id}",
            derived=bool(base.get("capex_defaulted", 0.0)),
        )


__all__ = [
    "DCFModel",
    "DCFResult",
    "DCFScenarioResult",
    "FCFFYear",
]
