"""Excel export: file has expected sheets + a formula cell evaluates (AGENTS_07)."""

from __future__ import annotations

import io

from fany_config import AdjustmentLine
from fany_models.excel_export import export_combined, export_dcf, export_lbo
from openpyxl import load_workbook


def _run(dcf_model, lbo_model, adjusted_financials):
    return dcf_model.run(adjusted_financials, run_id="r1"), lbo_model.run(
        adjusted_financials, run_id="r2"
    )


def _resolve(wb, cell_value):
    """Resolve a live-model input: a number, or an ``=Assumptions!C<n>`` ref."""
    if isinstance(cell_value, str) and cell_value.startswith("=Assumptions!"):
        return wb["Assumptions"][cell_value.split("!", 1)[1]].value
    return cell_value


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
    entry_mult = _resolve(wb, ws["B4"].value)
    exit_mult = _resolve(wb, ws["B7"].value)
    entry_ev = ws["B3"].value * entry_mult  # =B3*B4
    exit_ev = ws["B6"].value * exit_mult  # =B6*B7
    assert abs(entry_ev - base.entry_ev) < 1e-3
    assert abs((exit_ev - ws["B8"].value) - base.exit_equity) < 1e-3
    assert entry_mult > 0  # a real, editable entry multiple


def test_live_lbo_inputs_reference_the_assumptions_sheet(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    """AGENTS_26: editing a logged assumption drives the model (no dead literals).

    The entry/exit multiple and hold cells point at the Assumptions sheet, so
    changing an assumption there recomputes IRR/MOIC — the "assumptions sheet
    drives the model" property the plan asked for.
    """
    _, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_lbo(lbo)))
    ws = wb["Live LBO"]
    for cell in ("B4", "B7", "B9"):  # entry multiple, exit multiple, hold
        assert str(ws[cell].value).startswith("=Assumptions!"), f"{cell} not linked"
        assert isinstance(_resolve(wb, ws[cell].value), int | float)


def test_adjustment_log_sheet_carries_source_refs(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    """AGENTS_26: a chaseable adjustment-log sheet with a source-ref column."""
    _, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    adjustments = [
        AdjustmentLine(
            deal_id="d1",
            line_item_ulid="li-ebitda",
            delta_amount=3_200_000.0,
            rationale="Related-party rent add-back",
            confidence=0.9,
            ifrs_ref="IAS 24",
            rule_id="rp-rent",
            rule_version="2",
            source_refs=["doc:D12#p47", "doc:D12#p48"],
        )
    ]
    wb = load_workbook(io.BytesIO(export_lbo(lbo, adjustments)))
    assert "Adjustments" in wb.sheetnames
    text = "\n".join(
        str(c.value) for row in wb["Adjustments"].iter_rows() for c in row if c.value is not None
    )
    assert "Source refs" in text
    assert "doc:D12#p47" in text
    assert "Related-party rent add-back" in text
    assert "IAS 24" in text


def test_export_without_adjustments_has_no_adjustment_sheet(
    dcf_model, lbo_model, adjusted_financials
) -> None:
    _, lbo = _run(dcf_model, lbo_model, adjusted_financials)
    wb = load_workbook(io.BytesIO(export_lbo(lbo)))
    assert "Adjustments" not in wb.sheetnames
