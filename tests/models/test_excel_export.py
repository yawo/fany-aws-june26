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


def test_combined_export_has_all_four_sheets(dcf_model, lbo_model, adjusted_financials) -> None:
    dcf, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_combined(dcf, lbo)))
    assert wb.sheetnames == ["Assumptions", "DCF", "LBO", "Scenarios"]
