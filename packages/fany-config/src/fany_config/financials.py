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
    {
        "prior_value",
        "prior_period",
        "related_party_amount",
        "one_off",
        "one_off_amount",
        "scale",
        "comparatives",
    }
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
    """Latest period a primary statement reports revenue, EBIT or EBITDA for."""
    anchor = set(REVENUE_CANONICALS) | set(EBIT_CANONICALS) | set(EBITDA_CANONICALS)
    items = [i for i in items if i.get("statement_kind") != "notes"]
    periods = [
        str(i["period"]) for i in items if i.get("period") and i.get("canonical_ifrs") in anchor
    ]
    if not periods:
        periods = [str(i["period"]) for i in items if i.get("period")]
    return max(periods) if periods else None


def in_period(items: Iterable[Mapping[str, Any]], period: str | None) -> list[Mapping[str, Any]]:
    """Line items reported for ``period`` (``None`` matches undated items)."""
    return [i for i in items if (i.get("period") or None) == period]


#: Canonicals whose presence identifies the full income statement.
_PL_COVERAGE: frozenset[str] = (
    EBITDA_SCOPE_CANONICALS
    | DA_CANONICALS
    | frozenset({"ProfitBeforeTax", "IncomeTaxExpense", "ProfitForThePeriod"})
)


def _statement_key(item: Mapping[str, Any]) -> tuple[str, int]:
    page = item.get("page")
    return (str(item.get("source_document_ulid") or ""), page if isinstance(page, int) else -1)


def primary_statement(
    items: Iterable[Mapping[str, Any]], period: str | None, kind: str
) -> list[Mapping[str, Any]]:
    """The primary ``kind`` statement's own lines for ``period`` (bs | pl | cf).

    Annual reports print the same lines in several places (segment notes,
    IFRS-transition tables, five-year summaries), and an untitled notes table
    can carry a statement label. The primary statement is the ``kind`` table
    covering the most canonical lines of that kind; for the balance sheet and
    cash flow, the page nearest the primary income statement among those
    within reach of the widest coverage (condensed versions in the management
    report come earlier). Neighbouring pages are kept because a balance sheet
    spans assets / equity-and-liabilities. Empty when the period has no
    ``kind`` line.
    """
    items = list(items)
    scoped = [
        i
        for i in in_period(items, period)
        if i.get("statement_kind") == kind and _number(i) is not None
    ]
    # Count only the kind's own lines: a front-of-report key-figures table
    # mentions operating cash flow but is no cash-flow statement.
    from fany_config.ifrs_vocabulary import statement_canonicals

    wanted = (_PL_COVERAGE if kind == "pl" else None) or statement_canonicals(kind) or None
    coverage: dict[tuple[str, int], set[str]] = {}
    for item in scoped:
        canonical = item.get("canonical_ifrs")
        if canonical and (wanted is None or canonical in wanted):
            coverage.setdefault(_statement_key(item), set()).add(str(canonical))
    if not coverage:
        return scoped
    widest = max(len(lines) for lines in coverage.values())
    if kind == "pl":
        # The full income statement lists the most P&L lines; a later
        # IFRS-transition restatement ties at best, and loses on page order.
        doc, page = min(
            (k for k, lines in coverage.items() if len(lines) == widest),
            key=lambda k: (k[1], k[0]),
        )
    else:
        # Management reports print condensed balance sheets and cash flows
        # well before the financial statements. The primary ones sit next to
        # the primary income statement: nearest page within reach of the
        # widest coverage.
        anchor = primary_statement(items, period, "pl")
        anchor_doc, anchor_page = _statement_key(anchor[0]) if anchor else ("", 0)
        doc, page = min(
            (k for k, lines in coverage.items() if len(lines) >= 0.6 * widest),
            key=lambda k: (k[0] != anchor_doc, abs(k[1] - anchor_page), k[1]),
        )
    return [
        i for i in scoped if _statement_key(i)[0] == doc and abs(_statement_key(i)[1] - page) <= 1
    ]


def primary_pl(items: Iterable[Mapping[str, Any]], period: str | None) -> list[Mapping[str, Any]]:
    """The income statement's own lines for ``period`` (see :func:`primary_statement`)."""
    return primary_statement(items, period, "pl")


def primary_items(
    items: Iterable[Mapping[str, Any]], period: str | None
) -> list[Mapping[str, Any]]:
    """Lines of the period's primary P&L, balance sheet and cash-flow statement.

    Lines with no statement label (hand-built or legacy slices) are kept: they
    cannot be a notes table's duplicate of a statement line.
    """
    items = list(items)
    out = [i for kind in ("pl", "bs", "cf") for i in primary_statement(items, period, kind)]
    return out + [i for i in in_period(items, period) if not i.get("statement_kind")]


def pick(
    items: Iterable[Mapping[str, Any]], canonicals: Iterable[str], period: str | None
) -> Mapping[str, Any] | None:
    """The one line item carrying the first canonical of ``canonicals`` in ``period``.

    Never sums. Looks on the primary income statement first, then at any
    non-notes line of the period; lowest ULID wins a remaining tie.
    """
    items = list(items)
    canonicals = list(canonicals)
    for pool in (primary_pl(items, period), in_period(items, period)):
        candidates = [
            i for i in pool if _number(i) is not None and i.get("statement_kind") != "notes"
        ]
        for canonical in canonicals:
            hits = [i for i in candidates if i.get("canonical_ifrs") == canonical]
            if hits:
                hits.sort(key=lambda i: (i.get("statement_kind") != "pl", str(i.get("ulid", ""))))
                return hits[0]
    return None


def reported_ebitda(items: Iterable[Mapping[str, Any]], period: str | None) -> float | None:
    """EBITDA for one period: an explicit EBITDA line, else EBIT + |D&A|.

    D&A comes from the income statement that carries the EBIT line (a P&L
    showing depreciation and amortisation as two lines is summed), falling
    back to the cash-flow statement's depreciation add-back. When neither is
    available the answer is ``None``: EBIT is never passed off as EBITDA.
    """
    items = list(items)
    explicit = pick(items, EBITDA_CANONICALS, period)
    if explicit is not None:
        return _number(explicit)
    ebit_item = pick(items, EBIT_CANONICALS, period)
    if ebit_item is None:
        return None
    ebit = _number(ebit_item)
    key = _statement_key(ebit_item)
    statement = [
        i for i in in_period(items, period) if _statement_key(i) == key and _number(i) is not None
    ]
    da = [i for i in statement if i.get("canonical_ifrs") in DA_CANONICALS]
    if not da:
        cash_flow = [
            i
            for i in in_period(items, period)
            if i.get("canonical_ifrs") in DA_CASH_FLOW_CANONICALS
            and i.get("statement_kind") == "cf"
            and _number(i) is not None
        ]
        da = cash_flow[:1]
    if not da or ebit is None:
        return None
    return ebit + sum(abs(_number(i) or 0.0) for i in da)


def reported_revenue(items: Iterable[Mapping[str, Any]], period: str | None) -> float | None:
    item = pick(items, REVENUE_CANONICALS, period)
    return _number(item) if item is not None else None


def in_ebitda_scope(item: Mapping[str, Any]) -> bool:
    """True when an adjustment on this line item moves EBITDA."""
    if item.get("statement_kind") not in (None, "pl"):
        return False
    canonical = item.get("canonical_ifrs")
    if canonical:
        return canonical in EBITDA_SCOPE_CANONICALS
    return item.get("statement_kind") == "pl"


def bridge_adjustments(
    line_items: Iterable[Mapping[str, Any]],
    adjustments: Iterable[_AdjustmentLike],
    period: str | None,
) -> list[Any]:
    """The adjustments that bridge Reported -> Adjusted EBITDA for ``period``.

    Only lines of the primary income statement qualify: a notes table that
    re-states a P&L line (an asset schedule's impairment column, a segment
    table) must not move the headline number.
    """
    items = list(line_items)
    statement = {str(i.get("ulid", "")) for i in primary_pl(items, period)}
    by_ulid = {str(i.get("ulid", "")): i for i in items}
    out: list[Any] = []
    for adj in adjustments:
        item = by_ulid.get(adj.line_item_ulid)
        if item is None or (item.get("period") or None) != period:
            continue
        if statement and adj.line_item_ulid not in statement:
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
    "primary_items",
    "primary_pl",
    "primary_statement",
    "reported_ebitda",
    "reported_revenue",
    "signed_value",
    "summarise",
]
