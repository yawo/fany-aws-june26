"""Parser for the one supported workbook shape (DD Milestone 7).

Supported, explicitly: ``.xlsx`` only, with sheets classified by name alias
(``TB``/``TrialBalance``/``Balance``, ``PL``/``P&L``/``IncomeStatement``,
``BS``/``BalanceSheet``) or, for a trial balance, by its debit/credit header
row within the first 10 rows; a ``statement=pl|bs|tb`` metadata cell also
classifies a sheet. Trial-balance header: ``account_code|account_label|
debit|credit`` plus optional ``row_type`` (``detail|total``; totals are
excluded from detail sums and used by the stated-total tie-out). Monthly
P&L/BS header: optional ``account_code``, ``account_label``, one ``YYYY-MM``
column per month and an optional annual column (``YYYY``, ``FY YYYY`` or
``annual``). Currency and scale must be declared in metadata cells
(``currency=EUR``, ``scale=1000``, or adjacent label/value cells); there are
no EUR/x1 defaults. ``period=YYYY-MM`` declares the trial-balance period; optional
``entity=<label>`` declares the owning entity stamped on every record
(F4; absent = not declared, never inferred).

Anything else is an exception for review, never a guess: unsupported
extension (including ``.xls``/``.xlsm``), unknown sheet shape, missing or
conflicting currency/scale, ambiguous number text, a formula cell without a
cached value, negative debit/credit (sign ambiguity), duplicate
(sheet, account, period) rows. Numeric cells are primary; string amounts go
through a strict parser. Signed monthly values are preserved as stated.
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fany_config.reconciliation import (
    NormalizedRecord,
    ReconciliationException,
    RowType,
    StatementKind,
)
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

_SHEET_ALIASES: dict[str, StatementKind] = {
    "tb": StatementKind.TB,
    "trialbalance": StatementKind.TB,
    "balance": StatementKind.TB,
    "pl": StatementKind.PL,
    "p&l": StatementKind.PL,
    "incomestatement": StatementKind.PL,
    "bs": StatementKind.BS,
    "balancesheet": StatementKind.BS,
}
_IGNORED_SHEETS = {"metadata", "info", "readme", "cover"}
_CODE_HEADERS = {"account_code", "code", "compte", "account"}
_LABEL_HEADERS = {"account_label", "label", "libelle", "libellé", "account_name", "name"}
_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_ANNUAL_RE = re.compile(r"^(?:fy\s*)?(\d{4})$", re.IGNORECASE)
_META_RE = re.compile(r"^(currency|scale|period|statement|entity)\s*=\s*(.+)$", re.IGNORECASE)
# Strict amount text: plain or space-grouped thousands, one decimal
# separator. A lone separator with exactly three trailing digits (1.234 /
# 1,234) is ambiguous between thousands and decimals and is rejected.
_AMOUNT_RE = re.compile(r"^[+-]?(?:\d{1,3}(?: \d{3})+|\d+)(?:[.,]\d+)?$")
_AMBIGUOUS_RE = re.compile(r"^[+-]?\d+[.,]\d{3}$")


@dataclass
class WorkbookParseResult:
    document_sha256: str
    filename: str
    records: list[NormalizedRecord] = field(default_factory=list)
    exceptions: list[ReconciliationException] = field(default_factory=list)
    currency: str | None = None
    scale: int | None = None
    entity: str | None = None
    supported_format: bool = True


def _norm_header(value: Any) -> str:
    return str(value).strip().lower().replace(" ", "_") if value is not None else ""


def _norm_sheet(name: str) -> str:
    return re.sub(r"[\s_-]+", "", name.strip().lower())


def _cell_ref(sheet: str, row: int, col: int) -> str:
    return f"{sheet}!{get_column_letter(col)}{row}"


def _parse_amount_text(text: str) -> Decimal | None:
    """Strict string amount; ``None`` when ambiguous or malformed."""
    cleaned = text.strip().replace("\u202f", " ").replace("\xa0", " ")
    negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        negative = True
        cleaned = cleaned[1:-1].strip()
    if _AMBIGUOUS_RE.match(cleaned) or not _AMOUNT_RE.match(cleaned):
        return None
    normalized = cleaned.replace(" ", "").replace(",", ".")
    value = Decimal(normalized)
    return -value if negative else value


def _amount_from_cell(
    value: Any,
) -> tuple[Decimal | None, str | None]:
    """(amount, error_kind); empty cell -> (None, None)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, None
    if isinstance(value, bool) or isinstance(value, date | datetime):
        return None, "invalid_amount"
    if isinstance(value, int | float):
        return Decimal(str(value)), None
    if isinstance(value, str):
        parsed = _parse_amount_text(value)
        return (parsed, None) if parsed is not None else (None, "ambiguous_number")
    return None, "invalid_amount"


def _metadata(wb: Any) -> tuple[dict[str, set[str]], dict[str, str]]:
    """Workbook-level and per-sheet declared metadata values."""
    workbook_meta: dict[str, set[str]] = {}
    sheet_statement: dict[str, str] = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(min_row=1, max_row=min(10, ws.max_row or 1)):
            cells = list(row)
            for idx, cell in enumerate(cells):
                if not isinstance(cell.value, str):
                    continue
                text = cell.value.strip()
                match = _META_RE.match(text)
                key = value = None
                if match:
                    key, value = match.group(1).lower(), match.group(2).strip()
                elif text.lower() in {"currency", "scale", "period", "statement", "entity"}:
                    if idx + 1 < len(cells) and cells[idx + 1].value is not None:
                        key, value = text.lower(), str(cells[idx + 1].value).strip()
                if key and value:
                    if key == "statement":
                        sheet_statement[ws.title] = value.lower()
                    else:
                        workbook_meta.setdefault(key, set()).add(value)
    return workbook_meta, sheet_statement


def _header_row(ws: Any) -> tuple[int, dict[str, int], dict[int, tuple[str, str]]] | None:
    """Locate the header in the first 10 rows.

    Returns (row, named_columns, period_columns) where period_columns maps
    column index -> (period, period_kind).
    """
    for row_idx in range(1, min(10, ws.max_row or 1) + 1):
        named: dict[str, int] = {}
        periods: dict[int, tuple[str, str]] = {}
        for col_idx in range(1, (ws.max_column or 1) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if isinstance(value, date | datetime):
                periods[col_idx] = (f"{value.year:04d}-{value.month:02d}", "monthly")
                continue
            if value is None:
                continue
            text = str(value).strip()
            header = _norm_header(text)
            if header in _CODE_HEADERS:
                named.setdefault("account_code", col_idx)
            elif header in _LABEL_HEADERS:
                named.setdefault("account_label", col_idx)
            elif header in {"debit", "débit"}:
                named.setdefault("debit", col_idx)
            elif header in {"credit", "crédit"}:
                named.setdefault("credit", col_idx)
            elif header in {"row_type", "type"}:
                named.setdefault("row_type", col_idx)
            elif header == "period":
                named.setdefault("period", col_idx)
            elif _MONTH_RE.match(text):
                periods[col_idx] = (text, "monthly")
            elif _ANNUAL_RE.match(text) and header not in _CODE_HEADERS:
                periods[col_idx] = (text[-4:], "annual")
            elif header in {"annual", "total_year", "fy"}:
                periods[col_idx] = ("", "annual")  # year resolved from months
        has_label = "account_label" in named
        if has_label and ({"debit", "credit"} <= named.keys() or periods):
            return row_idx, named, periods
    return None


def _record_id(sha: str, sheet: str, cell_range: str, period: str | None, code: str) -> str:
    digest = hashlib.sha256(
        "\x1f".join([sha, sheet, cell_range, period or "", code]).encode()
    ).hexdigest()
    return f"rec_{digest[:24]}"


def _fmt(value: Decimal) -> str:
    return format(value, "f")


def parse_workbook(
    content: bytes, filename: str, *, document_id: str | None = None
) -> WorkbookParseResult:
    """Parse one workbook; exceptions instead of guesses on any deviation."""
    sha = hashlib.sha256(content).hexdigest()
    result = WorkbookParseResult(document_sha256=sha, filename=filename)
    if not filename.lower().endswith(".xlsx"):
        result.supported_format = False
        result.exceptions.append(
            ReconciliationException(
                kind="unsupported_format",
                message=(
                    f"unsupported workbook format for {filename!r}: only .xlsx "
                    "in the declared M7 shape is supported (.xls/.xlsm rejected)"
                ),
            )
        )
        return result
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True)
        wb_formulas = load_workbook(io.BytesIO(content), data_only=False)
    except Exception as exc:  # unreadable zip/workbook: exception, not a crash
        result.supported_format = False
        result.exceptions.append(
            ReconciliationException(kind="unreadable_workbook", message=str(exc))
        )
        return result

    meta, sheet_statement = _metadata(wb)
    for key in ("currency", "scale", "period", "entity"):
        if len(meta.get(key, set())) > 1:
            result.exceptions.append(
                ReconciliationException(
                    kind="ambiguous_metadata",
                    message=f"conflicting {key} declarations: {sorted(meta[key])}",
                )
            )
    currency = (
        next(iter(meta["currency"])).upper() if len(meta.get("currency", set())) == 1 else None
    )
    if currency is not None and not re.fullmatch(r"[A-Z]{3}", currency):
        result.exceptions.append(
            ReconciliationException(kind="invalid_currency", message=f"currency {currency!r}")
        )
        currency = None
    scale: int | None = None
    if len(meta.get("scale", set())) == 1:
        raw_scale = next(iter(meta["scale"]))
        try:
            scale = int(Decimal(raw_scale))
            if Decimal(raw_scale) != scale or scale <= 0:
                raise ValueError
        except Exception:
            result.exceptions.append(
                ReconciliationException(kind="invalid_scale", message=f"scale {raw_scale!r}")
            )
            scale = None
    if currency is None and not any(e.kind == "invalid_currency" for e in result.exceptions):
        result.exceptions.append(
            ReconciliationException(
                kind="missing_currency",
                message="currency not declared in workbook metadata; no default applied",
            )
        )
    if scale is None and not any(e.kind == "invalid_scale" for e in result.exceptions):
        result.exceptions.append(
            ReconciliationException(
                kind="missing_scale",
                message="scale not declared in workbook metadata; no default applied",
            )
        )
    result.currency, result.scale = currency, scale
    # F4: declared entity is optional (absence = not declared, no guess);
    # conflicting declarations already raised ambiguous_metadata above.
    entity = next(iter(meta["entity"])).strip() if len(meta.get("entity", set())) == 1 else None
    result.entity = entity or None
    if currency is None or scale is None or result.exceptions:
        return result
    tb_period = next(iter(meta["period"])) if len(meta.get("period", set())) == 1 else None

    seen: set[tuple[str, str, str, str]] = set()
    for ws in wb.worksheets:
        if _norm_sheet(ws.title) in _IGNORED_SHEETS:
            continue
        header = _header_row(ws)
        declared = sheet_statement.get(ws.title)
        statement = _SHEET_ALIASES.get(_norm_sheet(ws.title)) or _SHEET_ALIASES.get(
            ws.title.strip().lower()
        )
        if declared in {"tb", "pl", "bs"}:
            statement = StatementKind(declared)
        if header is None:
            if any(cell.value is not None for row in ws.iter_rows() for cell in row):
                result.exceptions.append(
                    ReconciliationException(
                        kind="unknown_sheet_shape",
                        message=f"sheet {ws.title!r} has no recognized header in first 10 rows",
                        sheet=ws.title,
                    )
                )
            continue
        header_row, named, period_cols = header
        if statement is None and {"debit", "credit"} <= named.keys():
            statement = StatementKind.TB
        if statement is None:
            result.exceptions.append(
                ReconciliationException(
                    kind="unknown_sheet_shape",
                    message=(
                        f"sheet {ws.title!r}: monthly columns but statement kind "
                        "not declared by sheet name or statement= metadata"
                    ),
                    sheet=ws.title,
                )
            )
            continue
        # Resolve a bare annual column's year from the monthly columns.
        month_years = {p[:4] for p, kind in period_cols.values() if kind == "monthly" and p}
        period_cols = {
            col: ((next(iter(month_years)) if len(month_years) == 1 else ""), kind)
            if kind == "annual" and not p
            else (p, kind)
            for col, (p, kind) in period_cols.items()
        }
        formula_ws = wb_formulas[ws.title]
        for row_idx in range(header_row + 1, (ws.max_row or header_row) + 1):
            code_cell = (
                ws.cell(row=row_idx, column=named["account_code"])
                if "account_code" in named
                else None
            )
            label_cell = ws.cell(row=row_idx, column=named["account_label"])
            code = (
                str(code_cell.value).strip()
                if code_cell is not None and code_cell.value is not None
                else None
            )
            label = str(label_cell.value).strip() if label_cell.value is not None else ""
            row_type = RowType.DETAIL
            if "row_type" in named:
                raw_type = ws.cell(row=row_idx, column=named["row_type"]).value
                if raw_type is not None and str(raw_type).strip():
                    normalized_type = str(raw_type).strip().lower()
                    if normalized_type in {"total", "subtotal"}:
                        row_type = RowType.TOTAL
                    elif normalized_type != "detail":
                        result.exceptions.append(
                            ReconciliationException(
                                kind="invalid_row_type",
                                message=f"row_type {raw_type!r} is not detail|total",
                                sheet=ws.title,
                                cell_range=_cell_ref(ws.title, row_idx, named["row_type"]),
                            )
                        )
                        continue
            if statement is StatementKind.TB:
                amounts: list[tuple[str | None, str, int, Decimal | None, Decimal | None]] = []
                debit, debit_err = _amount_from_cell(
                    ws.cell(row=row_idx, column=named["debit"]).value
                )
                credit, credit_err = _amount_from_cell(
                    ws.cell(row=row_idx, column=named["credit"]).value
                )
                period = tb_period
                if "period" in named:
                    raw_period = ws.cell(row=row_idx, column=named["period"]).value
                    period = str(raw_period).strip() if raw_period is not None else period
                amounts.append((period, "point", named["credit"], debit, credit))
                errors = [(named["debit"], debit_err), (named["credit"], credit_err)]
            else:
                amounts = []
                errors = []
                for col_idx, (period, period_kind) in sorted(period_cols.items()):
                    value, err = _amount_from_cell(ws.cell(row=row_idx, column=col_idx).value)
                    amounts.append((period or None, period_kind, col_idx, value, None))
                    errors.append((col_idx, err))
            if not label and not code:
                if any(a[3] is not None or a[4] is not None for a in amounts):
                    result.exceptions.append(
                        ReconciliationException(
                            kind="missing_account",
                            message="amount row without account code or label",
                            sheet=ws.title,
                            cell_range=f"{ws.title}!A{row_idx}",
                        )
                    )
                continue
            for period, period_kind, amount_col, first, second in amounts:
                cell_range = (
                    f"{get_column_letter(min(named.values()))}{row_idx}:"
                    f"{get_column_letter(max(amount_col, max(named.values())))}{row_idx}"
                    if statement is StatementKind.TB
                    else f"A{row_idx}:{get_column_letter(amount_col)}{row_idx}"
                )
                ref = f"{ws.title}!{cell_range}"
                # Formula cells: cached value only, never recomputed here.
                formula_cols = (
                    [named["debit"], named["credit"]]
                    if statement is StatementKind.TB
                    else [amount_col]
                )
                missing_cache = any(
                    formula_ws.cell(row=row_idx, column=c).data_type == "f"
                    and ws.cell(row=row_idx, column=c).value is None
                    for c in formula_cols
                )
                if missing_cache:
                    result.exceptions.append(
                        ReconciliationException(
                            kind="formula_without_cached_value",
                            message="formula cell has no cached value; not recomputed",
                            sheet=ws.title,
                            cell_range=ref,
                        )
                    )
                    continue
                error = next(
                    (
                        err
                        for col, err in errors
                        if err and (statement is StatementKind.TB or col == amount_col)
                    ),
                    None,
                )
                if error:
                    result.exceptions.append(
                        ReconciliationException(
                            kind=error,
                            message=f"amount text is ambiguous or invalid at {ref}",
                            sheet=ws.title,
                            cell_range=ref,
                        )
                    )
                    continue
                if statement is StatementKind.TB:
                    debit, credit = first, second
                    if debit is None and credit is None:
                        result.exceptions.append(
                            ReconciliationException(
                                kind="missing_amount",
                                message="trial-balance row with neither debit nor credit",
                                sheet=ws.title,
                                cell_range=ref,
                            )
                        )
                        continue
                    if (debit is not None and debit < 0) or (credit is not None and credit < 0):
                        result.exceptions.append(
                            ReconciliationException(
                                kind="sign_ambiguity",
                                message="negative debit/credit is sign-ambiguous; row excluded",
                                sheet=ws.title,
                                cell_range=ref,
                            )
                        )
                        continue
                    signed = (debit or Decimal(0)) - (credit or Decimal(0))
                    debit_out = _fmt(debit * scale) if debit is not None else None
                    credit_out = _fmt(credit * scale) if credit is not None else None
                else:
                    if first is None:
                        result.exceptions.append(
                            ReconciliationException(
                                kind="missing_amount",
                                message="monthly cell empty; zero is not assumed",
                                sheet=ws.title,
                                cell_range=ref,
                            )
                        )
                        continue
                    signed = first
                    debit_out = credit_out = None
                dup_key = (ws.title, code or label, period or "", row_type.value)
                if dup_key in seen:
                    result.exceptions.append(
                        ReconciliationException(
                            kind="duplicate_row",
                            message=f"duplicate (sheet, account, period) row at {ref}; first kept",
                            sheet=ws.title,
                            cell_range=ref,
                        )
                    )
                    continue
                seen.add(dup_key)
                raw_parts = [
                    str(ws.cell(row=row_idx, column=c).value)
                    for c in range(1, (ws.max_column or 1) + 1)
                    if ws.cell(row=row_idx, column=c).value is not None
                ]
                result.records.append(
                    NormalizedRecord(
                        id=_record_id(sha, ws.title, cell_range, period, code or label),
                        document_id=document_id,
                        entity=result.entity,
                        document_sha256=sha,
                        sheet=ws.title,
                        cell_range=cell_range,
                        row=row_idx,
                        account_code=code,
                        account_label=label or (code or ""),
                        statement=statement,
                        period=period,
                        period_kind=period_kind,
                        row_type=row_type,
                        debit=debit_out,
                        credit=credit_out,
                        amount=_fmt(signed * scale),
                        currency=currency,
                        scale=scale,
                        raw_text=" | ".join(raw_parts),
                    )
                )
    return result


__all__ = ["WorkbookParseResult", "parse_workbook"]
