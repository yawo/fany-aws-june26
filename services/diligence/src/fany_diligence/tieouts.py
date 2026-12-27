"""Deterministic tie-outs (DD Milestone 7).

Checks: trial-balance debit=credit, balance-sheet equation on mapping
categories (assets vs equity+liabilities detail; canonical subtotals such
as ``TotalAssets``/``TotalEquity`` and ``row_type=total`` rows are excluded
from the sums), monthly-to-annual P&L when an annual column is present,
stated totals, and missing expected periods. Default tolerance is
``max(1 currency unit, 0.1% of the larger side)``, recorded per check.
A check with absent inputs is ``not_assessed``, never a pass. A failed
check never modifies normalized records. Ageing, debt-schedule and cash
tie-outs are deferred until their source schemas exist.
"""

from __future__ import annotations

from decimal import Decimal

from fany_config.reconciliation import (
    AccountMapping,
    CheckStatus,
    NormalizedRecord,
    RowType,
    StatementKind,
    TieOutCheck,
)

DEFAULT_TOLERANCE_ABS = Decimal(1)
DEFAULT_TOLERANCE_REL = Decimal("0.001")
_SUBTOTAL_CANONICALS = {
    "TotalAssets",
    "TotalEquity",
    "EquityAttributableToShareholders",
}


def _fmt(value: Decimal) -> str:
    return format(value, "f")


def _check(
    *,
    kind: str,
    suffix: str,
    period: str | None,
    inputs: list[NormalizedRecord],
    left: Decimal | None,
    right: Decimal | None,
    tolerance_abs: Decimal,
    tolerance_rel: Decimal,
    exception: str | None = None,
    force_status: CheckStatus | None = None,
) -> TieOutCheck:
    difference = left - right if left is not None and right is not None else None
    tolerance = tolerance_abs
    if left is not None and right is not None:
        tolerance = max(tolerance_abs, tolerance_rel * max(abs(left), abs(right)))
    if force_status is not None:
        status = force_status
    elif difference is None:
        status = CheckStatus.NOT_ASSESSED
    else:
        status = CheckStatus.PASS if abs(difference) <= tolerance else CheckStatus.FAIL
    currencies = {r.currency for r in inputs}
    return TieOutCheck(
        check_id=f"{kind}:{suffix}",
        kind=kind,
        period=period,
        input_record_ids=[r.id for r in inputs],
        input_cell_refs=[f"{r.sheet}!{r.cell_range}" for r in inputs],
        tolerance_abs=_fmt(tolerance),
        tolerance_rel=_fmt(tolerance_rel),
        left=_fmt(left) if left is not None else None,
        right=_fmt(right) if right is not None else None,
        difference=_fmt(difference) if difference is not None else None,
        currency=next(iter(currencies)) if len(currencies) == 1 else None,
        status=status,
        exception=exception,
    )


def _not_assessed(kind: str, reason: str, tol_abs: Decimal, tol_rel: Decimal) -> TieOutCheck:
    return _check(
        kind=kind,
        suffix="not_assessed",
        period=None,
        inputs=[],
        left=None,
        right=None,
        tolerance_abs=tol_abs,
        tolerance_rel=tol_rel,
        exception=reason,
    )


def _run_tieouts_group(
    records: list[NormalizedRecord],
    mappings: list[AccountMapping],
    *,
    expected_periods: list[str] | None = None,
    tolerance_abs: Decimal = DEFAULT_TOLERANCE_ABS,
    tolerance_rel: Decimal = DEFAULT_TOLERANCE_REL,
) -> tuple[list[TieOutCheck], list[str]]:
    checks: list[TieOutCheck] = []
    detail = [r for r in records if r.row_type is RowType.DETAIL]
    totals = [r for r in records if r.row_type is RowType.TOTAL]
    mapping_by_id = {m.record_id: m for m in mappings}

    # Trial balance debit = credit, per period.
    tb = [r for r in detail if r.statement is StatementKind.TB]
    if not tb:
        checks.append(
            _not_assessed(
                "tb_debit_credit", "no trial-balance records", tolerance_abs, tolerance_rel
            )
        )
    for period in sorted({r.period for r in tb}, key=lambda p: p or ""):
        rows = [r for r in tb if r.period == period]
        left = sum((Decimal(r.debit) for r in rows if r.debit is not None), Decimal(0))
        right = sum((Decimal(r.credit) for r in rows if r.credit is not None), Decimal(0))
        checks.append(
            _check(
                kind="tb_debit_credit",
                suffix=period or "undated",
                period=period,
                inputs=rows,
                left=left,
                right=right,
                tolerance_abs=tolerance_abs,
                tolerance_rel=tolerance_rel,
            )
        )

    # Balance-sheet equation on categories, per period.
    bs = [r for r in detail if r.statement is StatementKind.BS]
    if not bs:
        checks.append(
            _not_assessed("bs_equation", "no balance-sheet records", tolerance_abs, tolerance_rel)
        )
    for period in sorted(
        {r.period for r in bs if r.period_kind == "monthly"}, key=lambda p: p or ""
    ):
        rows = [r for r in bs if r.period == period and r.period_kind == "monthly"]
        assets = Decimal(0)
        equity_liabilities = Decimal(0)
        used: list[NormalizedRecord] = []
        unmapped = 0
        for record in rows:
            mapping = mapping_by_id.get(record.id)
            if mapping is None or mapping.category is None:
                unmapped += 1
                continue
            if mapping.canonical in _SUBTOTAL_CANONICALS:
                continue  # subtotal trap: never double-count detail
            if mapping.category == "assets":
                assets += record.amount_decimal()
                used.append(record)
            elif mapping.category in {"equity", "liabilities"}:
                equity_liabilities += record.amount_decimal()
                used.append(record)
            else:
                unmapped += 1
        checks.append(
            _check(
                kind="bs_equation",
                suffix=period or "undated",
                period=period,
                inputs=used,
                left=assets,
                right=equity_liabilities,
                tolerance_abs=tolerance_abs,
                tolerance_rel=tolerance_rel,
                exception=(
                    f"{unmapped} balance-sheet record(s) unmapped and excluded; "
                    "equation not fully assessed"
                    if unmapped
                    else None
                ),
                force_status=CheckStatus.NOT_ASSESSED if unmapped else None,
            )
        )

    # Monthly-to-annual P&L, per account and year, when annual is present.
    pl_annual = [r for r in detail if r.statement is StatementKind.PL and r.period_kind == "annual"]
    if not pl_annual:
        checks.append(
            _not_assessed(
                "monthly_to_annual_pl",
                "no annual P&L column present",
                tolerance_abs,
                tolerance_rel,
            )
        )
    for annual in pl_annual:
        year = (annual.period or "")[:4]
        monthly = [
            r
            for r in detail
            if r.statement is StatementKind.PL
            and r.period_kind == "monthly"
            and (r.period or "").startswith(year)
            and (r.account_code or r.account_label) == (annual.account_code or annual.account_label)
            and r.sheet == annual.sheet
        ]
        checks.append(
            _check(
                kind="monthly_to_annual_pl",
                suffix=f"{annual.account_code or annual.account_label}:{year}",
                period=year or None,
                inputs=[*monthly, annual],
                left=sum((r.amount_decimal() for r in monthly), Decimal(0)),
                right=annual.amount_decimal(),
                tolerance_abs=tolerance_abs,
                tolerance_rel=tolerance_rel,
                exception=None if monthly else "annual column without monthly inputs",
                force_status=None if monthly else CheckStatus.NOT_ASSESSED,
            )
        )

    # Stated totals vs detail sums.
    if not totals:
        checks.append(
            _not_assessed("stated_total", "no stated total rows", tolerance_abs, tolerance_rel)
        )
    for total in totals:
        if total.statement is StatementKind.TB:
            rows = [r for r in tb if r.sheet == total.sheet and r.period == total.period]
            for side in ("debit", "credit"):
                stated = getattr(total, side)
                if stated is None:
                    continue
                checks.append(
                    _check(
                        kind="stated_total",
                        suffix=f"{total.sheet}:{side}:{total.period or 'undated'}",
                        period=total.period,
                        inputs=[*rows, total],
                        left=sum(
                            (Decimal(getattr(r, side)) for r in rows if getattr(r, side)),
                            Decimal(0),
                        ),
                        right=Decimal(stated),
                        tolerance_abs=tolerance_abs,
                        tolerance_rel=tolerance_rel,
                    )
                )
        else:
            rows = [
                r
                for r in detail
                if r.sheet == total.sheet
                and r.statement is total.statement
                and r.period == total.period
                and r.period_kind == total.period_kind
            ]
            checks.append(
                _check(
                    kind="stated_total",
                    suffix=f"{total.sheet}:{total.period or 'undated'}",
                    period=total.period,
                    inputs=[*rows, total],
                    left=sum((r.amount_decimal() for r in rows), Decimal(0)),
                    right=total.amount_decimal(),
                    tolerance_abs=tolerance_abs,
                    tolerance_rel=tolerance_rel,
                )
            )

    # Missing expected periods (exact period strings, e.g. YYYY-MM).
    present = {r.period for r in detail if r.period}
    missing = [p for p in (expected_periods or []) if p not in present]
    for period in missing:
        checks.append(
            _check(
                kind="missing_period",
                suffix=period,
                period=period,
                inputs=[],
                left=None,
                right=None,
                tolerance_abs=tolerance_abs,
                tolerance_rel=tolerance_rel,
                exception=f"expected period {period} has no normalized records",
                force_status=CheckStatus.FAIL,
            )
        )
    return checks, missing


def run_tieouts(
    records: list[NormalizedRecord],
    mappings: list[AccountMapping],
    *,
    expected_periods: list[str] | None = None,
    tolerance_abs: Decimal = DEFAULT_TOLERANCE_ABS,
    tolerance_rel: Decimal = DEFAULT_TOLERANCE_REL,
) -> tuple[list[TieOutCheck], list[str]]:
    """Run all applicable checks; returns (checks, missing_periods).

    F4: when records carry more than one distinct declared entity, checks
    run per entity so one entity's surplus can never mask another's
    deficit in a combined tie-out; check ids gain an ``entity:<label>:``
    segment. A single entity (or none declared, legacy) keeps the exact
    pre-F4 check ids. Records without a declared entity form their own
    ``entity:undeclared`` group rather than being merged into a named one.
    """
    entities = {r.entity for r in records}
    if len(entities) <= 1:
        return _run_tieouts_group(
            records,
            mappings,
            expected_periods=expected_periods,
            tolerance_abs=tolerance_abs,
            tolerance_rel=tolerance_rel,
        )
    checks: list[TieOutCheck] = []
    missing: list[str] = []
    for entity in sorted(entities, key=lambda e: e or ""):
        group = [r for r in records if r.entity == entity]
        group_ids = {r.id for r in group}
        group_checks, group_missing = _run_tieouts_group(
            group,
            [m for m in mappings if m.record_id in group_ids],
            expected_periods=expected_periods,
            tolerance_abs=tolerance_abs,
            tolerance_rel=tolerance_rel,
        )
        label = entity or "undeclared"
        for check in group_checks:
            kind, _, suffix = check.check_id.partition(":")
            checks.append(
                check.model_copy(update={"check_id": f"{kind}:entity:{label}:{suffix}"})
            )
        for period in group_missing:
            if period not in missing:
                missing.append(period)
    return checks, missing


__all__ = ["DEFAULT_TOLERANCE_ABS", "DEFAULT_TOLERANCE_REL", "run_tieouts"]
