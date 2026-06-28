"""LBO model: sources=uses; IRR matches a hand-computed fixture (AGENTS_07).

Covers the success criteria:
- /models/lbo returns IRR + MOIC for three scenarios.
- Debt schedule balances (sources=uses).
- IRR matches a hand-computed fixture within tolerance.
"""

from __future__ import annotations

import pytest
from fany_models.lbo import LBOModel, _irr


def test_lbo_sources_equal_uses(lbo_model: LBOModel, adjusted_financials) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r1")
    su = result.sources_uses
    assert su.total_sources() == pytest.approx(su.total_uses())
    # The plug line balances any rounding gap to zero.
    assert "plug" in su.uses
    assert abs(su.uses["plug"]) < 1e-6


def test_lbo_returns_irr_moic_three_scenarios(lbo_model: LBOModel, adjusted_financials) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r1")
    names = {s.scenario.value for s in result.scenarios}
    assert names == {"base", "upside", "downside"}
    assert -0.5 < result.irr < 1.0
    assert result.moic > 0
    for s in result.scenarios:
        assert s.narrative
        assert s.entry_equity > 0


def test_lbo_irr_matches_hand_computed_fixture(adjusted_financials) -> None:
    # Minimal hand-computed LBO: entry equity 100, exit equity 200, no interim CF.
    # IRR over 5y = 200**(1/5)/100**(1/5) - 1 = 2**(1/5) - 1.

    expected = 2 ** (1 / 5) - 1
    cfs = [-100.0, 0.0, 0.0, 0.0, 0.0, 200.0]
    assert _irr(cfs) == pytest.approx(expected, abs=1e-6)


def test_lbo_debt_schedule_amortises(lbo_model: LBOModel, adjusted_financials) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r1")
    sched = result.debt_schedule
    assert len(sched) == lbo_model.hold
    # Opening of year 1 = initial debt; closing of year N = ending debt.
    assert sched[0].opening_balance > 0
    for y in sched:
        # Interest = opening * rate (simple amortisation).
        assert y.interest == pytest.approx(y.opening_balance * lbo_model.debt_rate)
        # Closing never negative.
        assert y.closing_balance >= -1e-9
        # Opening of year y+1 = closing of year y.
    for prev, nxt in zip(sched, sched[1:], strict=False):
        assert nxt.opening_balance == pytest.approx(prev.closing_balance)


def test_lbo_scenarios_differ_on_exit_multiple(lbo_model: LBOModel, adjusted_financials) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r1")
    by_name = {s.scenario.value: s for s in result.scenarios}
    assert by_name["upside"].exit_multiple > by_name["base"].exit_multiple
    assert by_name["downside"].exit_multiple < by_name["base"].exit_multiple
    assert by_name["upside"].irr > by_name["downside"].irr
