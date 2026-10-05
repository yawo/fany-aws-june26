"""DCF model: known inputs -> expected equity value within tolerance (AGENTS_07).

Covers the success criteria:
- /models/dcf on a fixture deal returns a sane equity value with WACC
  components traceable to the Damodaran snapshot version.
- Sensitivity: changing the driving assumption by +/-10% moves the output.
"""

from __future__ import annotations

import pytest
from fany_models.dcf import DCFModel


def test_dcf_returns_sane_equity_value(dcf_model: DCFModel, adjusted_financials) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1")
    assert result.equity_value > 0
    # Sanity: equity value scales with EBITDA. ~2m EBITDA, 5y, 9.65% WACC -> EV in the
    # 8-14m band for the base scenario.
    assert 5_000_000 < result.equity_value < 20_000_000
    assert result.enterprise_value >= result.equity_value - 1.0
    assert 0.05 < result.wacc < 0.20
    assert result.snapshot_version.startswith("v")


def test_wacc_components_traceable_to_damodaran(dcf_model: DCFModel, adjusted_financials) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1")
    comp = result.components
    assert comp.snapshot_version == result.snapshot_version
    # Germany 10y fixture = 2.5%; Europe ERP = 5.5%; Technology beta = 1.28.
    assert comp.risk_free_rate == pytest.approx(0.025)
    assert comp.equity_risk_premium == pytest.approx(0.055)
    assert comp.beta == pytest.approx(1.28)
    # CAPM cost of equity = 0.025 + 1.28 * 0.055 = 0.0954.
    assert comp.cost_of_equity == pytest.approx(0.025 + 1.28 * 0.055)
    assert result.wacc == pytest.approx(
        0.025 + 1.28 * 0.055
    )  # debt_weight=0 -> WACC = cost of equity


def test_sensitivity_moves_output_with_driving_assumption(
    dcf_model: DCFModel, adjusted_financials
) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1")
    sens = result.sensitivity
    assert len(sens) == 25  # 5 growth x 5 wacc
    # +/-10% growth moves EV: the highest-growth row > the lowest-growth row at the
    # central WACC.
    central_wacc = result.wacc
    at_wacc = [r for r in sens if abs(r["wacc"] - central_wacc) < 1e-9]
    at_wacc.sort(key=lambda r: r["growth"])
    assert at_wacc[-1]["enterprise_value"] > at_wacc[0]["enterprise_value"]


def test_dcf_records_assumptions_with_damodaran_source(
    dcf_model: DCFModel, adjusted_financials
) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1")
    keys = {a.key for a in result.assumptions.assumptions}
    assert "wacc.risk_free_rate" in keys
    assert "wacc.equity_risk_premium" in keys
    assert "wacc.beta" in keys
    for a in result.assumptions.assumptions:
        if a.key.startswith("wacc."):
            assert a.source.startswith("damodaran:")
            assert a.snapshot_version == result.snapshot_version
            assert a.rationale
