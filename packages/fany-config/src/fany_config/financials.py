"""Reported → adjusted EBITDA arithmetic: the one number the product exists for.

Single source of truth for how Fany turns line items into Reported EBITDA,
Adjusted EBITDA and the bridge between them. The agents ``finalise`` node,
the output bridge, the models and the dashboard all read the figures this
module produces; nothing else sums line items.

Sign convention (REVIEW_OPUS_OCT M4)
------------------------------------
* Line items are stored **in units of currency** (the extractor applies the
  table's scale: TEUR → ×1,000, €m → ×1,000,000).
* Income lines are positive. **Expense lines are negative** (the extractor
  forces ``-abs(value)`` on every canonical in :data:`EXPENSE_CANONICALS`,
  whatever sign the filing printed). Cash-flow outflows are negative too.
* An adjustment's ``delta_amount`` is its **effect on EBITDA**: positive raises
  EBITDA, negative lowers it. Because expenses are negative, the usual
  add-back ``delta = -line_item.value`` is positive, and applying the delta to
  its line item and to EBITDA moves both by the same amount.

Periods (REVIEW_OPUS_OCT C1)
----------------------------
Every line item carries ``period`` (fiscal year ``"2018"``, or ``"2018-Q3"``
for interim filings). Figures are computed **per period** and never summed
across periods or documents. The headline period is the latest one that
reports revenue or operating profit.

Bridge invariant (REVIEW_OPUS_OCT C2)
-------------------------------------
``adjusted.ebitda == reported.ebitda + Σ delta`` over the adjustments in
EBITDA scope for the headline period (:func:`bridge_adjustments`).
Adjustments outside that scope (balance-sheet items, prior periods, items
below EBITDA such as D&A or tax) stay in the adjustment log but cannot move
the headline number.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol

#: Revenue canonicals, in priority order (the first one present wins).
REVENUE_CANONICALS: tuple[str, ...] = ("Revenue", "NetRevenue", "SalesRevenue")

#: An explicit EBITDA line on the face of the P&L wins over EBIT + D&A.
EBITDA_CANONICALS: tuple[str, ...] = ("EBITDA",)

#: Operating profit (EBIT) canonicals, in priority order.
EBIT_CANONICALS: tuple[str, ...] = (
    "OperatingProfitEBIT",
    "EarningsBeforeInterestAndTax",
    "OperatingProfitOrLoss",
)

#: Depreciation & amortisation on the P&L; the cash-flow add-back is the fallback.
DA_CANONICALS: frozenset[str] = frozenset({"DepreciationAndAmortisation"})
DA_CASH_FLOW_CANONICALS: frozenset[str] = frozenset({"DepreciationCashFlowAdjustment"})

#: Operating expenses that sit above EBITDA (an adjustment here moves EBITDA).
OPERATING_EXPENSE_CANONICALS: frozenset[str] = frozenset(
    {
        "CostOfMaterials",
        "CostOfSales",
        "CostOfServices",
        "PersonnelExpense",
        "OtherOperatingExpense",
        "AdministrativeExpense",
        "DistributionCosts",
        "ResearchAndDevelopmentExpense",
        "RestructuringExpense",
        "ImpairmentLoss",
        "ShareBasedPaymentExpense",
        "LossOnDisposal",
        "FairValueLoss",
        "ForeignExchangeLoss",
        "LitigationExpense",
        "IntegrationCosts",
        "ExplorationExpense",
        "AuditFee",
    }
)

#: Every canonical stored negative (expenses + cash outflows), per the sign convention.
EXPENSE_CANONICALS: frozenset[str] = OPERATING_EXPENSE_CANONICALS | frozenset(
    {
        "DepreciationAndAmortisation",
        "DepreciationOfRightOfUseAssets",
        "FinancialExpense",
        "InterestExpense",
        "InterestOnLeaseLiabilities",
        "IncomeTaxExpense",
        "CapitalExpenditure",
        "DividendsPaid",
        "LeasePayments",
    }
)

#: Lines whose adjustments move EBITDA (revenue, other income, operating costs, subtotals).
EBITDA_SCOPE_CANONICALS: frozenset[str] = (
    frozenset(REVENUE_CANONICALS)
    | frozenset(EBITDA_CANONICALS)
    | frozenset(EBIT_CANONICALS)
    | OPERATING_EXPENSE_CANONICALS
    | frozenset({"OtherOperatingIncome"})
)

#: ``extra`` keys the extraction + enrichment pipeline actually writes on line
#: items. A rule that reads any other key can never fire (REVIEW_OPUS_OCT C4),
#: so the rule-pack loader rejects it.
LINE_ITEM_EXTRA_KEYS: frozenset[str] = frozenset(
    {"prior_value", "prior_period", "related_party_amount", "one_off", "scale", "comparatives"}
)


class _AdjustmentLike(Protocol):
    line_item_ulid: str
    delta_amount: float


def signed_value(canonical: str | None, value: float | None) -> float | None:
    """Apply the sign convention: expenses and cash outflows are negative."""
    if value is None or canonical not in EXPENSE_CANONICALS:
        return value
    return -abs(value)


def _number(item: Mapping[str, Any]) -> float | None:
    value = item.get("value")
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def headline_period(items: Iterable[Mapping[str, Any]]) -> str | None:
    """Latest period that reports revenue, EBIT or EBITDA (None when undated)."""
    anchor = set(REVENUE_CANONICALS) | set(EBIT_CANONICALS) | set(EBITDA_CANONICALS)
    items = list(items)
    periods = [
        str(i["period"]) for i in items if i.get("period") and i.get("canonical_ifrs") in anchor
    ]
    if not periods:
        periods = [str(i["period"]) for i in items if i.get("period")]
    return max(periods) if periods else None


def in_period(items: Iterable[Mapping[str, Any]], period: str | None) -> list[Mapping[str, Any]]:
    """Line items reported for ``period`` (``None`` matches undated items)."""
    return [i for i in items if (i.get("period") or None) == period]


def pick(
    items: Iterable[Mapping[str, Any]], canonicals: Iterable[str], period: str | None
) -> Mapping[str, Any] | None:
    """The one line item carrying the first canonical of ``canonicals`` in ``period``.

    Never sums: when several documents report the same canonical for the same
    period, the P&L-labelled one with the lowest ULID wins (deterministic).
    """
    candidates = [i for i in in_period(items, period) if _number(i) is not None]
    for canonical in canonicals:
        hits = [i for i in candidates if i.get("canonical_ifrs") == canonical]
        if hits:
            hits.sort(key=lambda i: (i.get("statement_kind") != "pl", str(i.get("ulid", ""))))
            return hits[0]
    return None


def reported_ebitda(items: Iterable[Mapping[str, Any]], period: str | None) -> float | None:
    """EBITDA for one period: an explicit EBITDA line, else EBIT + |D&A|.

    D&A is taken from the same document as the EBIT line (a P&L that shows
    depreciation and amortisation as two lines is summed), falling back to the
    cash-flow statement's depreciation add-back. When neither is available the
    answer is ``None``: EBIT is never passed off as EBITDA.
    """
    items = list(items)
    explicit = pick(items, EBITDA_CANONICALS, period)
    if explicit is not None:
        return _number(explicit)
    ebit_item = pick(items, EBIT_CANONICALS, period)
    if ebit_item is None:
        return None
    ebit = _number(ebit_item)
    scoped = in_period(items, period)
    doc = ebit_item.get("source_document_ulid")
    for canonicals in (DA_CANONICALS, DA_CASH_FLOW_CANONICALS):
        da = [i for i in scoped if i.get("canonical_ifrs") in canonicals and _number(i) is not None]
        same_doc = [i for i in da if i.get("source_document_ulid") == doc]
        chosen = same_doc or da[:1]
        if chosen and ebit is not None:
            return ebit + sum(abs(_number(i) or 0.0) for i in chosen)
    return None


def reported_revenue(items: Iterable[Mapping[str, Any]], period: str | None) -> float | None:
    item = pick(items, REVENUE_CANONICALS, period)
    return _number(item) if item is not None else None


def in_ebitda_scope(item: Mapping[str, Any]) -> bool:
    """True when an adjustment on this line item moves EBITDA."""
    canonical = item.get("canonical_ifrs")
    if canonical:
        return canonical in EBITDA_SCOPE_CANONICALS
    return item.get("statement_kind") == "pl"


def bridge_adjustments(
    line_items: Iterable[Mapping[str, Any]],
    adjustments: Iterable[_AdjustmentLike],
    period: str | None,
) -> list[Any]:
    """The adjustments that bridge Reported → Adjusted EBITDA for ``period``."""
    by_ulid = {str(i.get("ulid", "")): i for i in line_items}
    out: list[Any] = []
    for adj in adjustments:
        item = by_ulid.get(adj.line_item_ulid)
        if item is None or (item.get("period") or None) != period:
            continue
        if in_ebitda_scope(item):
            out.append(adj)
    return out


def apply_deltas(
    line_items: Iterable[Mapping[str, Any]], adjustments: Iterable[_AdjustmentLike]
) -> list[dict[str, Any]]:
    """Line items with every adjustment delta applied (non-destructive)."""
    by_ulid = {str(i.get("ulid", "")): dict(i) for i in line_items}
    for adj in adjustments:
        item = by_ulid.get(adj.line_item_ulid)
        if item is not None:
            item["value"] = (_number(item) or 0.0) + float(adj.delta_amount)
    return list(by_ulid.values())


def summarise(
    line_items: list[dict[str, Any]], adjustments: list[_AdjustmentLike]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(reported, adjusted)`` headline figures for the latest period.

    Returns plain dicts (``period``, ``ebitda``, ``revenue``, ``line_items``)
    so callers wrap them in their own contract. The adjusted EBITDA is the
    reported EBITDA plus the in-scope deltas, so the bridge closes by
    construction.
    """
    period = headline_period(line_items)
    ebitda = reported_ebitda(line_items, period)
    revenue = reported_revenue(line_items, period)
    scoped = bridge_adjustments(line_items, adjustments, period)
    by_ulid = {str(i.get("ulid", "")): i for i in line_items}
    revenue_delta = sum(
        float(a.delta_amount)
        for a in scoped
        if by_ulid[a.line_item_ulid].get("canonical_ifrs") in REVENUE_CANONICALS
    )
    reported = {"period": period, "ebitda": ebitda, "revenue": revenue, "line_items": line_items}
    adjusted = {
        "period": period,
        "ebitda": None if ebitda is None else ebitda + sum(float(a.delta_amount) for a in scoped),
        "revenue": None if revenue is None else revenue + revenue_delta,
        "line_items": apply_deltas(line_items, adjustments),
    }
    return reported, adjusted


__all__ = [
    "DA_CANONICALS",
    "EBITDA_CANONICALS",
    "EBITDA_SCOPE_CANONICALS",
    "EBIT_CANONICALS",
    "EXPENSE_CANONICALS",
    "LINE_ITEM_EXTRA_KEYS",
    "OPERATING_EXPENSE_CANONICALS",
    "REVENUE_CANONICALS",
    "apply_deltas",
    "bridge_adjustments",
    "headline_period",
    "in_ebitda_scope",
    "in_period",
    "pick",
    "reported_ebitda",
    "reported_revenue",
    "signed_value",
    "summarise",
]
