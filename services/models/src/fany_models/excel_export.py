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

from fany_config import AdjustmentLine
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


def export_dcf(result: DCFResult, adjustments: list[AdjustmentLine] | None = None) -> bytes:
    """Render a DCF result to a 4-sheet workbook (Assumptions/DCF/LBO/Scenarios).

    When ``adjustments`` is supplied, an "Adjustments" sheet lists each EBITDA
    add-back with its source refs so the printed model is chaseable.
    """
    wb = Workbook()
    _assumptions_sheet(wb, result.assumptions, snapshot=result.snapshot_version, model="DCF")
    _dcf_sheet(wb, result)
    _scenarios_sheet(wb, result.scenarios)
    # LBO sheet left empty in a DCF-only export; included for schema stability.
    ws = wb.create_sheet("LBO")
    ws.append(["(DCF run — see DCF sheet)"])
    _style_header(ws, 1)
    _adjustment_log_sheet(wb, adjustments)
    return _to_bytes(wb)


def export_lbo(
    result: LBOResult,
    adjustments: list[AdjustmentLine] | None = None,
    provenance: list[Any] | None = None,
) -> bytes:
    wb = Workbook()
    assumptions_index = _assumptions_sheet(wb, result.assumptions, snapshot=None, model="LBO")
    _lbo_sheet(wb, result)
    _live_lbo_sheet(wb, result, assumptions_index)
    _scenarios_sheet_lbo(wb, result.scenarios)
    ws = wb.create_sheet("DCF")
    ws.append(["(LBO run — see LBO sheet)"])
    _style_header(ws, 1)
    _adjustment_log_sheet(wb, adjustments)
    if provenance:
        _provenance_sheet(wb, provenance)
    return _to_bytes(wb)


def _provenance_sheet(wb: Workbook, provenance: list[Any]) -> None:
    """DD M9: model-input provenance envelopes, aligned with JSON output."""
    ws = wb.create_sheet("Provenance")
    ws.append(
        ["input", "value", "currency", "period", "case", "source_kind", "finding_id", "label"]
    )
    _style_header(ws, 8)
    for item in provenance:
        data = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
        ws.append(
            [
                data.get("name"),
                data.get("value"),
                data.get("currency"),
                data.get("period"),
                data.get("case"),
                data.get("source_kind"),
                data.get("finding_id"),
                data.get("assumption_label"),
            ]
        )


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


def _live_lbo_sheet(wb: Workbook, result: LBOResult, assumptions_index: dict[str, int]) -> None:
    """AGENTS_26 living Excel: a bullet-LBO model in *formulas*.

    Change the entry multiple (B4) and Excel/LibreOffice recomputes entry EV →
    entry equity → MOIC → IRR with no macros. For a single entry/exit LBO,
    ``IRR = MOIC^(1/hold) - 1`` is exact, so the workbook is a real tool, not a
    dead snapshot. The multiple/hold inputs *reference the Assumptions sheet*
    (``=Assumptions!C<row>``) when logged, so editing an assumption there flows
    straight through to MOIC/IRR — the "assumptions sheet drives the model"
    property the plan asked for.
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

    # Prefer a live link to the Assumptions sheet; fall back to the literal so a
    # run that didn't log the assumption still produces a usable model.
    entry_multiple_cell = _assumption_ref(assumptions_index, "entry_multiple") or entry_multiple
    exit_multiple_cell = _assumption_ref(assumptions_index, "exit_multiple") or base.exit_multiple
    hold_cell = _assumption_ref(assumptions_index, "hold_period") or hold

    ws.append(["Live LBO model — edit the inputs; outputs recompute (no macros)"])
    ws.append(["Input", "Value"])
    ws.append(["Entry EBITDA", entry_ebitda])  # B3
    ws.append(["Entry multiple (x)", entry_multiple_cell])  # B4  <- the driving input
    ws.append(["Net debt at entry", base.entry_ev - base.entry_equity])  # B5
    ws.append(["Exit EBITDA", exit_ebitda])  # B6
    ws.append(["Exit multiple (x)", exit_multiple_cell])  # B7
    ws.append(["Net debt at exit", base.exit_ev - base.exit_equity])  # B8
    ws.append(["Hold (years)", hold_cell])  # B9
    ws.append([])
    ws.append(["Output", "Formula"])
    ws.append(["Entry EV", "=B3*B4"])  # B12
    ws.append(["Entry equity", "=B12-B5"])  # B13
    ws.append(["Exit EV", "=B6*B7"])  # B14
    ws.append(["Exit equity", "=B14-B8"])  # B15
    ws.append(["MOIC", "=B15/B13"])  # B16
    ws.append(["IRR", "=B16^(1/B9)-1"])  # B17
    _style_header(ws, 2)


def _assumption_ref(assumptions_index: dict[str, int], key_leaf: str) -> str | None:
    """Cross-sheet reference to a logged assumption's value cell, or None.

    The Assumptions sheet writes the value in column C, so a logged
    ``entry_multiple`` at row 7 becomes ``=Assumptions!C7``.
    """
    row = assumptions_index.get(key_leaf)
    return f"=Assumptions!C{row}" if row else None


def _adjustment_log_sheet(wb: Workbook, adjustments: list[AdjustmentLine] | None) -> None:
    """EBITDA adjustment log with a source-ref column (AGENTS_26).

    A partner reading the printed model can chase every add-back to its
    evidence via ``Source refs``. Skipped entirely when no adjustments are
    threaded in (a DCF/LBO run without the adjusted-financials context).
    """
    if not adjustments:
        return
    ws = wb.create_sheet("Adjustments")
    headers = ["Line item", "Δ Amount", "Rationale", "IFRS ref", "Rule", "Source refs"]
    ws.append(headers)
    for adj in adjustments:
        rule = adj.rule_id or ""
        if adj.rule_version:
            rule = f"{rule} v{adj.rule_version}" if rule else f"v{adj.rule_version}"
        ws.append(
            [
                adj.line_item_ulid,
                adj.delta_amount,
                adj.rationale,
                adj.ifrs_ref or "",
                rule,
                "; ".join(adj.source_refs),
            ]
        )
    _style_header(ws, len(headers))


def export_combined(
    dcf: DCFResult, lbo: LBOResult, adjustments: list[AdjustmentLine] | None = None
) -> bytes:
    wb = Workbook()
    # The DCF+LBO assumptions live on one sheet; its index drives the live LBO.
    lbo_index = _assumptions_sheet(
        wb, dcf.assumptions, snapshot=dcf.snapshot_version, model="DCF+LBO"
    )
    _dcf_sheet(wb, dcf)
    _lbo_sheet(wb, lbo)
    _live_lbo_sheet(wb, lbo, lbo_index)
    _scenarios_sheet(wb, dcf.scenarios)
    _adjustment_log_sheet(wb, adjustments)
    return _to_bytes(wb)


def _assumptions_index(log: AssumptionsLog, *, header_offset: int) -> dict[str, int]:
    """Map each assumption key-leaf to its 1-based row in the Assumptions sheet.

    Layout: row 1 = Model, (optional) Damodaran snapshot, blank, header, data.
    Prefers the BASE-scenario row per leaf so a live reference points at the
    canonical value, not a scenario override.
    """
    # row 1 Model + optional snapshot + blank + header => data starts here.
    first_data_row = 2 + header_offset + 1 + 1
    index: dict[str, int] = {}
    is_base: dict[str, bool] = {}
    for i, a in enumerate(log.assumptions):
        leaf = a.key.rsplit(".", 1)[-1]
        base = a.scenario.value.lower() == "base"
        if leaf not in index or (base and not is_base.get(leaf, False)):
            index[leaf] = first_data_row + i
            is_base[leaf] = base
    return index


def _assumptions_sheet(
    wb: Workbook, log: AssumptionsLog, *, snapshot: str | None, model: str
) -> dict[str, int]:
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
    return _assumptions_index(log, header_offset=1 if snapshot else 0)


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
