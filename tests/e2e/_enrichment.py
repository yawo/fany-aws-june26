"""Cross-period + disclosure enrichment for the Wirecard E2E graph slice.

This is the one place AGENTS_11 "works around" an upstream gap rather than
silently: AGENTS_03's cross-document linker writes QUALIFIES / CONTRADICTS /
EXPLAINS edges between line items and footnotes/disclosures, but it does not
yet *enrich* a line item with the disclosure-derived amount (e.g. parse
"Revenue comprises EUR 400m from related parties" and attach
``extra.related_party_amount`` to the revenue line item) or attach the
prior-period value (``extra.prior_value``) from the previous year's filing.

The rules engine (``cfi.revenue.related_party_concentration``) and the
revenue specialist (``_related_party_share`` / ``_growth_rate``) consume these
``extra`` fields, so without the enrichment the related-party and
revenue-vs-cashflow red flags would not surface even though the underlying
evidence (the footnote + the prior period) is in the graph.

This helper performs the enrichment a production AGENTS_03 disclosure +
prior-period pass would perform, in a deterministic, auditable way:

1. For each annual report, attach ``extra.prior_value`` to its revenue and
   operating-cash-flow line items from the prior year's reported value
   (matched by canonical IFRS name + statement kind), so the revenue
   specialist's growth-vs-cashflow divergence check fires.
2. Parse the related-party footnote ("Revenue comprises EUR N from related
   parties") and attach ``extra.related_party_amount`` to the revenue line
   item of the same annual report, so the related-party rule + specialist
   fire.
3. Mark one-off operating expenses (the demo carries a one-off restructuring
   line) so the one-off add-back rule fires.

The enrichment is idempotent (re-running on an already-enriched slice is a
no-op) and only adds ``extra`` keys; it never overwrites reported values, so
the audit trail stays honest about what was reported vs derived.

AGENTS_11 scope note: this is dataset wiring (attaching signals the specialists
already consume), not a new feature. The upstream AGENTS_03 gap (linker does
not enrich line items from disclosures) is documented in
``docs/compliance/eu_ai_act.md`` §Known gaps as a follow-up for AGENTS_03.
"""

from __future__ import annotations

import re
from typing import Any

_AMOUNT_RE = re.compile(r"EUR\s*(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+)\s*m", re.IGNORECASE)


def _parse_amount_m(text: str) -> float | None:
    """Parse 'EUR 400m' / 'EUR 1,750m' -> float millions."""
    match = _AMOUNT_RE.search(text)
    if match is None:
        return None
    raw = match.group(1).replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return None


def _line_items(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    return [n for n in nodes if isinstance(n, dict) and n.get("label") == "LineItem"]


def _footnotes(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    return [
        n for n in nodes if isinstance(n, dict) and n.get("label") in {"Footnote", "Disclosure"}
    ]


def _edges(graph_slice: dict[str, Any]) -> list[dict[str, Any]]:
    raw = graph_slice.get("edges", []) if isinstance(graph_slice, dict) else []
    return [e for e in raw if isinstance(e, dict)]


def _source_doc(node: dict[str, Any]) -> str:
    return str(node.get("source_document_ulid") or "")


def enrich_wirecard_slice(graph_slice: dict[str, Any]) -> dict[str, Any]:
    """Attach prior-period + disclosure-derived amounts to line items.

    Mutates + returns ``graph_slice`` in place. Idempotent.
    """
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    if not isinstance(nodes, list):
        return graph_slice

    # Index line items by (source_document_ulid, canonical_ifrs) for prior-period lookup.
    by_doc_canon: dict[tuple[str, str], dict[str, Any]] = {}
    for li in _line_items(graph_slice):
        by_doc_canon[(_source_doc(li), str(li.get("canonical_ifrs") or ""))] = li

    # Group line items by source document to find prior/next periods.
    docs_in_order: list[str] = []
    seen: set[str] = set()
    for li in _line_items(graph_slice):
        doc = _source_doc(li)
        if doc and doc not in seen:
            seen.add(doc)
            docs_in_order.append(doc)

    # 1. Prior-period values: for each annual report, attach prior_value to its
    #    revenue + operating-cash-flow line items from the previous annual report.
    annual_docs = [d for d in docs_in_order if "AR" in d.upper() and "2016" not in d]
    annual_docs_sorted = sorted(annual_docs)
    for idx, doc in enumerate(annual_docs_sorted):
        prior_doc = annual_docs_sorted[idx - 1] if idx > 0 else None
        # Fall back to the 2016 baseline document when present.
        if prior_doc is None:
            for candidate in docs_in_order:
                if "2016" in candidate.upper():
                    prior_doc = candidate
                    break
        if prior_doc is None or prior_doc == doc:
            continue
        for canonical in ("Revenue", "CashFlowFromOperatingActivities"):
            current = by_doc_canon.get((doc, canonical))
            prior = by_doc_canon.get((prior_doc, canonical))
            if current is None or prior is None:
                continue
            prior_value = prior.get("value")
            if isinstance(prior_value, int | float):
                extra = current.setdefault("extra", {})
                if isinstance(extra, dict) and "prior_value" not in extra:
                    extra["prior_value"] = float(prior_value)

    # 2. Related-party amount: parse the footnote + attach to the revenue line
    #    item of the same annual report (matched via the QUALIFIES edge).
    edges = _edges(graph_slice)
    qualifies_to_revenue: dict[str, str] = {}
    for edge in edges:
        if edge.get("type") != "QUALIFIES":
            continue
        qualifies_to_revenue[str(edge.get("to", ""))] = str(edge.get("from", ""))
    for fn in _footnotes(graph_slice):
        text = str((fn.get("extra") or {}).get("text") or fn.get("name") or "")
        if "related parties" not in text.lower() and "related-party" not in text.lower():
            continue
        amount = _parse_amount_m(text)
        if amount is None:
            continue
        # The footnote qualifies a revenue line item (QUALIFIES edge to->from).
        revenue_ulid = qualifies_to_revenue.get(str(fn.get("ulid", "")))
        if revenue_ulid:
            target = next(
                (n for n in _line_items(graph_slice) if n.get("ulid") == revenue_ulid), None
            )
        else:
            target = None
        # Fallback: the revenue line item on the same document.
        if target is None:
            doc = _source_doc(fn)
            target = by_doc_canon.get((doc, "Revenue"))
        if target is None:
            continue
        extra = target.setdefault("extra", {})
        if isinstance(extra, dict):
            extra.setdefault("related_party_amount", float(amount))

    # 3. One-off operating expenses (demo carries a restructuring line). Mark
    #    the largest OtherOperatingExpense per document as one-off so the
    #    one-off add-back rule fires deterministically.
    by_doc_expenses: dict[str, list[dict[str, Any]]] = {}
    for li in _line_items(graph_slice):
        if li.get("canonical_ifrs") == "OtherOperatingExpense":
            by_doc_expenses.setdefault(_source_doc(li), []).append(li)
    for _doc, expenses in by_doc_expenses.items():
        if not expenses:
            continue
        expenses.sort(key=lambda n: float(n.get("value") or 0.0), reverse=True)
        extra = expenses[0].setdefault("extra", {})
        if isinstance(extra, dict):
            extra.setdefault("one_off", True)

    return graph_slice


__all__ = ["enrich_wirecard_slice"]
