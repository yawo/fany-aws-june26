"""Excel export: assumptions + DCF + LBO + scenarios sheets (AGENTS_07).

Produces a ``.xlsx`` with four sheets (Assumptions, DCF, LBO, Scenarios) so a
VP can pull the assumptions into their own model (PRD: "Excel export mandatory.
Every VP will want to pull DCF assumptions into their own model."). Uses
``openpyxl``; formulas live where a VP expects them so the workbook is
extendable, not a dead snapshot.

The Assumptions sheet cites the Damodaran snapshot version (PRD success
criterion: "assumptions sheet cites Damodaran snapshot").
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from fany_models.assumptions import AssumptionsLog
from fany_models.dcf import DCFResult
from fany_models.lbo import LBOResult

HEADER_FONT = Font(bold=True)
HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")


def _style_header(ws: Any, ncols: int) -> None:
    for col in range(1, ncols + 1):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
    ws.freeze_panes = "A2"
    for col in range(1, ncols + 1):
        ws.column_dimensions[get_column_letter(col)].width = 22


def export_dcf(result: DCFResult) -> bytes:
    """Render a DCF result to a 4-sheet workbook (Assumptions/DCF/LBO/Scenarios)."""
    wb = Workbook()
    _assumptions_sheet(wb, result.assumptions, snapshot=result.snapshot_version, model="DCF")
    _dcf_sheet(wb, result)
    _scenarios_sheet(wb, result.scenarios)
    # LBO sheet left empty in a DCF-only export; included for schema stability.
    ws = wb.create_sheet("LBO")
    ws.append(["(DCF run — see DCF sheet)"])
    _style_header(ws, 1)
    return _to_bytes(wb)


def export_lbo(result: LBOResult) -> bytes:
    wb = Workbook()
    _assumptions_sheet(wb, result.assumptions, snapshot=None, model="LBO")
    _lbo_sheet(wb, result)
    _live_lbo_sheet(wb, result)
    _scenarios_sheet_lbo(wb, result.scenarios)
    ws = wb.create_sheet("DCF")
    ws.append(["(LBO run — see LBO sheet)"])
    _style_header(ws, 1)
    return _to_bytes(wb)


def _assumption_value(result: LBOResult, key_leaf: str, default: float) -> float:
    """Read a logged assumption value by its exact dotted-key leaf.

    Matches the final segment exactly (``lbo.hold_period`` -> ``hold_period``)
    rather than a substring, so ``hold`` can't accidentally bind to an unrelated
    key like ``holdco_debt`` and corrupt the live-LBO IRR formula.
    """
    for a in result.assumptions.assumptions:
        if a.key.rsplit(".", 1)[-1] == key_leaf:
            return float(a.value)
    return default


def _live_lbo_sheet(wb: Workbook, result: LBOResult) -> None:
    """AGENTS_26 living Excel: a bullet-LBO model in *formulas*.

    Change the entry multiple (B4) and Excel/LibreOffice recomputes entry EV →
    entry equity → MOIC → IRR with no macros. For a single entry/exit LBO,
    ``IRR = MOIC^(1/hold) - 1`` is exact, so the workbook is a real tool, not a
    dead snapshot.
    """
    base = next((s for s in result.scenarios if "base" in s.scenario.value.lower()), None)
    if base is None and result.scenarios:
        base = result.scenarios[0]
    ws = wb.create_sheet("Live LBO")
    if base is None:
        ws.append(["(no scenario to build a live model from)"])
        _style_header(ws, 1)
        return

    entry_multiple = _assumption_value(result, "entry_multiple", 8.0)
    hold = _assumption_value(result, "hold_period", 5.0) or 5.0
    entry_ebitda = base.entry_ev / entry_multiple if entry_multiple else base.entry_ev
    exit_ebitda = base.exit_ev / base.exit_multiple if base.exit_multiple else base.exit_ev

    ws.append(["Live LBO model — edit the inputs; outputs recompute (no macros)"])
    ws.append(["Input", "Value"])
    ws.append(["Entry EBITDA", entry_ebitda])            # B3
    ws.append(["Entry multiple (x)", entry_multiple])    # B4  <- the driving input
    ws.append(["Net debt at entry", base.entry_ev - base.entry_equity])  # B5
    ws.append(["Exit EBITDA", exit_ebitda])              # B6
    ws.append(["Exit multiple (x)", base.exit_multiple]) # B7
    ws.append(["Net debt at exit", base.exit_ev - base.exit_equity])     # B8
    ws.append(["Hold (years)", hold])                    # B9
    ws.append([])
    ws.append(["Output", "Formula"])
    ws.append(["Entry EV", "=B3*B4"])                    # B12
    ws.append(["Entry equity", "=B12-B5"])               # B13
    ws.append(["Exit EV", "=B6*B7"])                     # B14
    ws.append(["Exit equity", "=B14-B8"])                # B15
    ws.append(["MOIC", "=B15/B13"])                      # B16
    ws.append(["IRR", "=B16^(1/B9)-1"])                  # B17
    _style_header(ws, 2)


def export_combined(dcf: DCFResult, lbo: LBOResult) -> bytes:
    wb = Workbook()
    _assumptions_sheet(wb, dcf.assumptions, snapshot=dcf.snapshot_version, model="DCF+LBO")
    _dcf_sheet(wb, dcf)
    _lbo_sheet(wb, lbo)
    _live_lbo_sheet(wb, lbo)
    _scenarios_sheet(wb, dcf.scenarios)
    return _to_bytes(wb)


def _assumptions_sheet(
    wb: Workbook, log: AssumptionsLog, *, snapshot: str | None, model: str
) -> None:
    ws = wb.active
    ws.title = "Assumptions"
    ws.append(["Model", model])
    if snapshot:
        ws.append(["Damodaran snapshot", snapshot])
    ws.append([])
    headers = [
        "Key",
        "Label",
        "Value",
        "Unit",
        "Rationale",
        "Source",
        "Derived",
        "Confidence",
        "Scenario",
        "Snapshot version",
    ]
    ws.append(headers)
    for a in log.assumptions:
        ws.append(
            [
                a.key,
                a.label,
                a.value,
                a.unit,
                a.rationale,
                a.source,
                a.derived,
                a.confidence,
                a.scenario.value,
                a.snapshot_version,
            ]
        )
    _style_header(ws, len(headers))


def _dcf_sheet(wb: Workbook, result: DCFResult) -> None:
    ws = wb.create_sheet("DCF")
    ws.append(["DCF model"])
    ws.append(["WACC", result.wacc])
    ws.append(["Equity value", result.equity_value])
    ws.append(["Enterprise value", result.enterprise_value])
    ws.append(["Damodaran snapshot", result.snapshot_version])
    ws.append([])
    # Per-scenario FCFF projection with a live formula summing PV of FCFF.
    for sc in result.scenarios:
        ws.append(
            [
                f"{sc.scenario.value}",
                "Growth",
                sc.growth,
                "Terminal growth",
                sc.terminal_growth,
                "WACC",
                sc.wacc,
            ]
        )
        ws.append(["Year", "Revenue", "EBITDA", "EBIT", "NOPAT", "Capex", "ΔWC", "FCFF"])
        start_row = ws.max_row + 1
        for y in sc.fcff_years:
            ws.append([y.year, y.revenue, y.ebitda, y.ebit, y.nopat, y.capex, y.delta_wc, y.fcff])
        # Formula cell: sum of FCFF column. Placed so the VP can extend rows.
        end_row = ws.max_row
        fcff_col = "H"
        ws.cell(row=end_row + 1, column=9, value=f"=SUM({fcff_col}{start_row}:{fcff_col}{end_row})")
        ws.cell(row=end_row + 1, column=8, value="Σ FCFF (formula)")
        ws.append(["Terminal value", sc.terminal_value])
        ws.append(["Narrative", sc.narrative])
        ws.append([])
    _style_header(ws, 9)


def _lbo_sheet(wb: Workbook, result: LBOResult) -> None:
    ws = wb.create_sheet("LBO")
    ws.append(["LBO model"])
    ws.append(["IRR", result.irr])
    ws.append(["MOIC", result.moic])
    ws.append([])
    ws.append(["Sources & Uses"])
    ws.append(["Sources"])
    for k, v in result.sources_uses.sources.items():
        ws.append([k, v])
    ws.append(["Total sources", result.sources_uses.total_sources()])
    ws.append(["Uses"])
    for k, v in result.sources_uses.uses.items():
        ws.append([k, v])
    ws.append(["Total uses", result.sources_uses.total_uses()])
    ws.append([])
    ws.append(["Debt schedule (base scenario)"])
    headers = ["Year", "Opening", "Interest", "Mandatory amort", "Cash sweep", "Closing"]
    ws.append(headers)
    for d in result.debt_schedule:
        ws.append(
            [
                d.year,
                d.opening_balance,
                d.interest,
                d.mandatory_amort,
                d.cash_sweep,
                d.closing_balance,
            ]
        )
    end_row = ws.max_row
    # Formula: closing balance of last year (a VP-checkable cell).
    ws.append(
        [
            "Ending debt (formula)",
            f"=F{end_row}",
        ]
    )
    _style_header(ws, len(headers))


def _scenarios_sheet(wb: Workbook, scenarios: list[Any]) -> None:
    ws = wb.create_sheet("Scenarios")
    headers = ["Scenario", "Growth", "WACC", "Terminal growth", "EV", "Equity", "Narrative"]
    ws.append(headers)
    for s in scenarios:
        ws.append(
            [
                s.scenario.value,
                s.growth,
                s.wacc,
                s.terminal_growth,
                s.enterprise_value,
                s.equity_value,
                s.narrative,
            ]
        )
    _style_header(ws, len(headers))


def _scenarios_sheet_lbo(wb: Workbook, scenarios: list[Any]) -> None:
    ws = wb.create_sheet("Scenarios")
    headers = [
        "Scenario",
        "Exit multiple",
        "Entry EV",
        "Entry equity",
        "Exit EV",
        "Exit equity",
        "IRR",
        "MOIC",
        "Narrative",
    ]
    ws.append(headers)
    for s in scenarios:
        ws.append(
            [
                s.scenario.value,
                s.exit_multiple,
                s.entry_ev,
                s.entry_equity,
                s.exit_ev,
                s.exit_equity,
                s.irr,
                s.moic,
                s.narrative,
            ]
        )
    _style_header(ws, len(headers))


def _to_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


__all__ = ["export_combined", "export_dcf", "export_lbo"]
