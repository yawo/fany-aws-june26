"""Excel export: file has expected sheets + a formula cell evaluates (AGENTS_07)."""

from __future__ import annotations

import io

from fany_models.excel_export import export_combined, export_dcf, export_lbo
from openpyxl import load_workbook


def _run(dcf_model, lbo_model, adjusted_financials):
    return dcf_model.run(adjusted_financials, run_id="r1"), lbo_model.run(
        adjusted_financials, run_id="r2"
    )


def test_dcf_export_has_four_sheets(dcf_model, lbo_model, adjusted_financials) -> None:
    dcf, _ = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_dcf(dcf)))
    assert wb.sheetnames == ["Assumptions", "DCF", "Scenarios", "LBO"]


def test_assumptions_sheet_cites_damodaran_snapshot(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    dcf, _ = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_dcf(dcf)))
    ws = wb["Assumptions"]
    text = "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert dcf.snapshot_version in text
    assert "Damodaran snapshot" in text


def test_export_has_a_formula_cell(dcf_model, lbo_model, adjusted_financials) -> None:
    dcf, _ = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_dcf(dcf)))
    formulas = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas.append(c.value)
    assert formulas, "expected at least one formula cell"


def test_lbo_export_has_sources_uses_and_schedule(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    _, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_lbo(lbo)))
    ws = wb["LBO"]
    text = "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)
    assert "Sources" in text
    assert "Uses" in text
    assert "Debt schedule" in text
    assert "Total sources" in text
    assert "Total uses" in text


def test_combined_export_has_all_sheets(dcf_model, lbo_model, adjusted_financials) -> None:
    dcf, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_combined(dcf, lbo)))
    # "Live LBO" (AGENTS_26) sits between the static LBO sheet and Scenarios.
    assert wb.sheetnames == ["Assumptions", "DCF", "LBO", "Live LBO", "Scenarios"]


def test_living_excel_recomputes_from_entry_multiple(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    """AGENTS_26 gate: the entry-multiple cell drives IRR/MOIC via live formulas."""
    _, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_lbo(lbo)))
    ws = wb["Live LBO"]
    # The output cells are formulas (not dead values) referencing the inputs.
    assert ws["B12"].value == "=B3*B4"  # Entry EV = EBITDA x entry multiple
    assert ws["B16"].value == "=B15/B13"  # MOIC = exit equity / entry equity
    assert ws["B17"].value == "=B16^(1/B9)-1"  # IRR from MOIC + hold
    # The input cells faithfully decompose the model's entry/exit values, so a
    # real spreadsheet recomputes a consistent MOIC/IRR when the multiple moves.
    base = next(
        (s for s in lbo.scenarios if "base" in s.scenario.value.lower()), lbo.scenarios[0]
    )
    entry_ev = ws["B3"].value * ws["B4"].value  # =B3*B4
    exit_ev = ws["B6"].value * ws["B7"].value  # =B6*B7
    assert abs(entry_ev - base.entry_ev) < 1e-3
    assert abs((exit_ev - ws["B8"].value) - base.exit_equity) < 1e-3
    assert ws["B4"].value > 0  # a real, editable entry multiple
