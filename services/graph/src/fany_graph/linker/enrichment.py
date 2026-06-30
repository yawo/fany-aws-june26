"""Disclosure + prior-period line-item enrichment (AGENTS_03).

The cross-document linker writes QUALIFIES / CONTRADICTS / EXPLAINS edges
between line items and footnotes/disclosures. This module performs the
*enrichment* a production disclosure pass would do: it derives structured
amounts from the disclosures/footnotes the linker already classified and
attaches them as ``extra`` fields on the line items the downstream rules
(AGENTS_04) and specialists (AGENTS_06) consume:

- ``extra.prior_value`` on a revenue / operating-cash-flow line item, from
  the same canonical IFRS line item on the prior annual report (matched by
  canonical IFRS name + source document). Drives the revenue-vs-cashflow
  divergence flag + the management-narrative inconsistency flag.
- ``extra.related_party_amount`` on a revenue line item, parsed from a
  footnote/disclosure text that mentions related parties ("Revenue comprises
  EUR N from related parties"). Drives the related-party concentration rule
  + the revenue specialist add-back.
- ``extra.one_off`` on the largest ``OtherOperatingExpense`` per annual report
  when a one-off / restructuring disclosure is present. Drives the one-off
  expense add-back rule.

The pass is **idempotent** (re-running on an already-enriched slice is a
no-op) and only adds ``extra`` keys; it never overwrites reported values, so
the audit trail stays honest about what was reported vs derived.

This closes the AGENTS_03 follow-up tracked in
``docs/compliance/eu_ai_act.md`` §Known gaps and the round-2 review finding
NEW-GAP-1: the test-side ``tests/e2e/_enrichment.py`` helper was the only
place these ``extra`` fields were attached, so a production run against real
filings would not surface the related-party or revenue-vs-cashflow red flags
even though the underlying evidence (footnote + prior period) was in the
graph. Moving the enrichment into the linker makes the M9 gate honest: a
production run no longer depends on the test-side helper.
"""

from __future__ import annotations

import re
from typing import Any, Protocol, runtime_checkable

#: Canonical IFRS names whose prior-period value drives a divergence flag.
_PRIOR_VALUE_CANONICALS: frozenset[str] = frozenset({"Revenue", "CashFlowFromOperatingActivities"})

#: Canonical IFRS names a one-off add-back rule consumes.
_ONE_OFF_CANONICALS: frozenset[str] = frozenset(
    {"OperatingExpense", "AdminExpense", "OtherExpense", "OtherOperatingExpense"}
)

#: Regex for "EUR 400m" / "EUR 1,750m" / "EUR 400 million" amounts in millions.
_AMOUNT_RE = re.compile(
    r"EUR\s*(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+)\s*(?:m\b|million\b)",
    re.IGNORECASE,
)

#: Keywords that mark a footnote/disclosure as related-party-bearing.
_RELATED_PARTY_KEYWORDS: tuple[str, ...] = (
    "related parties",
    "related-party",
    "related party",
)

#: Keywords that mark a footnote/disclosure as a one-off / restructuring item.
_ONE_OFF_KEYWORDS: tuple[str, ...] = (
    "restructuring",
    "one-off",
    "one off",
    "non-recurring",
    "exceptional",
    "impairment",
)


def _parse_amount_m(text: str) -> float | None:
    """Parse 'EUR 400m' / 'EUR 1,750m' -> float millions, or None."""
    match = _AMOUNT_RE.search(text)
    if match is None:
        return None
    raw = match.group(1).replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


@runtime_checkable
class _NodeUpdater(Protocol):
    """Minimal contract the enrichment pass needs to merge ``extra`` keys.

    The :class:`fany_graph.registry.GraphRegistry` satisfies this via
    :meth:`update_node_extra`; tests can inject a thin wrapper over an
    in-memory store.
    """

    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool: ...


def _node_label(node: dict[str, Any]) -> str:
    return str(node.get("label") or "")


def _source_doc(node: dict[str, Any]) -> str:
    return str(node.get("source_document_ulid") or "")


def _node_extra(node: dict[str, Any]) -> dict[str, Any]:
    extra = node.get("extra")
    return extra if isinstance(extra, dict) else {}


def _node_text(node: dict[str, Any]) -> str:
    """Best-effort verbatim text for a footnote/disclosure/MD&A node."""
    extra = _node_extra(node)
    parts: list[str] = []
    name = node.get("name")
    if name:
        parts.append(str(name))
    if extra.get("text"):
        parts.append(str(extra["text"]))
    return " ".join(p for p in parts if p).strip()


def _is_disclosure(node: dict[str, Any]) -> bool:
    return _node_label(node) in {"Footnote", "Disclosure"}


def _is_line_item(node: dict[str, Any]) -> bool:
    return _node_label(node) == "LineItem"


def _order_annual_documents(line_items: list[dict[str, Any]]) -> list[str]:
    """Annual-report source-document ULIDs in chronological order.

    Annual reports are recognised by a year-bearing document ULID (the demo
    carries ``...AR2016...``); any year-bearing document is treated as an
    annual report so the prior-period lookup is robust to naming conventions.
    """
    seen: set[str] = set()
    ordered: list[str] = []
    for li in line_items:
        doc = _source_doc(li)
        if not doc or doc in seen:
            continue
        upper = doc.upper()
        if not re.search(r"20\d{2}", upper):
            continue
        seen.add(doc)
        ordered.append(doc)
    return sorted(ordered)


def _line_items(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    return [n for n in nodes if isinstance(n, dict) and _is_line_item(n)]


def _disclosures(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    return [n for n in nodes if isinstance(n, dict) and _is_disclosure(n)]


def _edges(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    raw = graph_slice.get("edges", []) if isinstance(graph_slice, dict) else []
    return [e for e in raw if isinstance(e, dict)]


def _index_by(
    line_items: list[dict[str, Any]], key_fn: Any
) -> dict[tuple[str, str], dict[str, Any]]:
    """Index line items by ``(source_document_ulid, canonical_ifrs)``."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for li in line_items:
        out[(_source_doc(li), str(li.get("canonical_ifrs") or ""))] = li
    return out


def _revenue_target_for_disclosure(
    disclosure: dict[str, Any],
    line_items: list[dict[str, Any]],
    by_doc_canon: dict[tuple[str, str], dict[str, Any]],
    edges: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Resolve the revenue line item a related-party disclosure qualifies.

    Prefers a QUALIFIES edge from the disclosure to a revenue line item;
    falls back to the revenue line item on the same source document.
    """
    fn_ulid = str(disclosure.get("ulid", ""))
    qualifies_to_revenue: dict[str, str] = {}
    for edge in edges:
        if edge.get("type") != "QUALIFIES":
            continue
        # QUALIFIES edge: from=line item, to=disclosure (see LinkerGraph).
        if str(edge.get("to", "")) != fn_ulid:
            continue
        qualifies_to_revenue[fn_ulid] = str(edge.get("from", ""))
    revenue_ulid = qualifies_to_revenue.get(fn_ulid)
    if revenue_ulid:
        target = next((n for n in line_items if n.get("ulid") == revenue_ulid), None)
        if target is not None:
            return target
    doc = _source_doc(disclosure)
    return by_doc_canon.get((doc, "Revenue"))


def enrich_line_items(
    graph_slice: dict[str, Any],
    *,
    updater: _NodeUpdater,
) -> dict[str, Any]:
    """Attach disclosure + prior-period derived amounts to line items.

    Mutates ``graph_slice`` (node dicts) in place *and* persists the merged
    ``extra`` via ``updater.update_node_extra`` so a production run that reads
    the graph back from FalkorDB sees the derived fields. Idempotent: an
    already-present ``extra`` key is never overwritten.
    """
    if not isinstance(graph_slice, dict):
        return graph_slice

    line_items = _line_items(graph_slice)
    disclosures = _disclosures(graph_slice)
    edges = _edges(graph_slice)
    if not line_items:
        return graph_slice

    by_doc_canon = _index_by(line_items, _source_doc)
    annual_docs = _order_annual_documents(line_items)

    _attach_prior_values(line_items, annual_docs, by_doc_canon, updater)
    _attach_related_party_amounts(line_items, disclosures, by_doc_canon, edges, updater)
    _attach_one_off_flags(line_items, disclosures, by_doc_canon, updater)

    return graph_slice


def _merge_extra(
    node: dict[str, Any],
    key: str,
    value: Any,
    *,
    updater: _NodeUpdater,
) -> None:
    """Idempotently attach ``key`` -> ``value`` to the node's ``extra`` dict.

    Persists via ``updater`` only when the node carries a ULID + the key is
    new, so re-running the enrichment pass on an already-enriched graph is a
    no-op (the idempotency invariant AGENTS_03's resumability depends on).
    """
    extra = node.setdefault("extra", {})
    if not isinstance(extra, dict):
        return
    if extra.get(key) is not None:
        return
    extra[key] = value
    ulid = str(node.get("ulid", ""))
    if ulid:
        updater.update_node_extra(ulid, {key: value})


def _attach_prior_values(
    line_items: list[dict[str, Any]],
    annual_docs: list[str],
    by_doc_canon: dict[tuple[str, str], dict[str, Any]],
    updater: _NodeUpdater,
) -> None:
    """Attach ``extra.prior_value`` from the previous annual report."""
    for idx, doc in enumerate(annual_docs):
        prior_doc = annual_docs[idx - 1] if idx > 0 else None
        if prior_doc is None or prior_doc == doc:
            continue
        for canonical in _PRIOR_VALUE_CANONICALS:
            current = by_doc_canon.get((doc, canonical))
            prior = by_doc_canon.get((prior_doc, canonical))
            if current is None or prior is None:
                continue
            prior_value = prior.get("value")
            if isinstance(prior_value, int | float):
                _merge_extra(current, "prior_value", float(prior_value), updater=updater)


def _attach_related_party_amounts(
    line_items: list[dict[str, Any]],
    disclosures: list[dict[str, Any]],
    by_doc_canon: dict[tuple[str, str], dict[str, Any]],
    edges: list[dict[str, Any]],
    updater: _NodeUpdater,
) -> None:
    """Attach ``extra.related_party_amount`` to revenue line items."""
    for fn in disclosures:
        text = _node_text(fn).lower()
        if not any(kw in text for kw in _RELATED_PARTY_KEYWORDS):
            continue
        amount = _parse_amount_m(text)
        if amount is None:
            continue
        target = _revenue_target_for_disclosure(fn, line_items, by_doc_canon, edges)
        if target is None:
            continue
        _merge_extra(target, "related_party_amount", float(amount), updater=updater)


def _attach_one_off_flags(
    line_items: list[dict[str, Any]],
    disclosures: list[dict[str, Any]],
    by_doc_canon: dict[tuple[str, str], dict[str, Any]],
    updater: _NodeUpdater,
) -> None:
    """Mark the largest operating-expense line item per document as one-off.

    Only fires when a one-off / restructuring disclosure is present on the
    document, so the deterministic marker mirrors what an analyst would flag
    from the notes rather than guessing on every filing.
    """
    one_off_docs: set[str] = set()
    for fn in disclosures:
        text = _node_text(fn).lower()
        if any(kw in text for kw in _ONE_OFF_KEYWORDS):
            doc = _source_doc(fn)
            if doc:
                one_off_docs.add(doc)
    if not one_off_docs:
        return
    by_doc_expenses: dict[str, list[dict[str, Any]]] = {}
    for li in line_items:
        canonical = str(li.get("canonical_ifrs") or "")
        if canonical not in _ONE_OFF_CANONICALS:
            continue
        doc = _source_doc(li)
        if doc not in one_off_docs:
            continue
        by_doc_expenses.setdefault(doc, []).append(li)
    for _doc, expenses in by_doc_expenses.items():
        if not expenses:
            continue
        expenses.sort(key=lambda n: float(n.get("value") or 0.0), reverse=True)
        _merge_extra(expenses[0], "one_off", True, updater=updater)


__all__ = ["enrich_line_items"]
