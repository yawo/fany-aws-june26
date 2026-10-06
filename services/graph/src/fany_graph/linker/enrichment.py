"""Disclosure + prior-period line-item enrichment (AGENTS_03).

The cross-document linker writes QUALIFIES / CONTRADICTS / EXPLAINS edges
between line items and footnotes/disclosures. This module performs the
*enrichment* a production disclosure pass would do: it derives structured
amounts from the disclosures/footnotes the linker already classified and
attaches them as ``extra`` fields on the line items the downstream rules
(AGENTS_04) and specialists (AGENTS_06) consume:

- ``extra.prior_value`` on any line item that has none yet, from the same
  canonical IFRS line item reported for the previous period (``period`` minus
  one year) — usually by an earlier annual report. The statement parser
  already fills it from a filing's own comparative column; this is the
  cross-document fallback. Drives the revenue-vs-cashflow divergence flag,
  DSO trends and the management-narrative inconsistency flag.
- ``extra.related_party_amount`` on a revenue line item, parsed (in units of
  currency, like every line-item value) from a footnote/disclosure text that
  mentions related parties ("Revenue comprises EUR 400m from related parties"). Drives the related-party concentration rule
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

#: Canonical IFRS names a one-off add-back rule consumes.
_ONE_OFF_CANONICALS: frozenset[str] = frozenset({"OtherOperatingExpense", "AdministrativeExpense"})

#: "EUR 400m" / "€1,750m" / "EUR 400 million" / "EUR 1.2bn" / "EUR 400k".
_AMOUNT_RE = re.compile(
    r"(?:EUR|€)\s*(\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+)\s*"
    r"(bn\b|billion\b|m\b|mn\b|million\b|k\b|thousand\b)",
    re.IGNORECASE,
)
_AMOUNT_SCALE = {"bn": 1e9, "billion": 1e9, "m": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3}

#: Keywords that mark a footnote/disclosure as related-party-bearing.
_RELATED_PARTY_KEYWORDS: tuple[str, ...] = (
    "related parties",
    "related-party",
    "related party",
)

#: A charge the sentence places in D&A is already outside EBITDA. Not French
#: "dépréciation", which also names receivable write-downs inside opex.
_BELOW_EBITDA_WORDS: tuple[str, ...] = (
    "amortisation",
    "amortization",
    "depreciation",
    "abschreibung",
    "amortissement",
    "afschrijving",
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


def _parse_amount(text: str) -> float | None:
    """Parse 'EUR 400m' / 'EUR 1,750m' / 'EUR 1.2bn' -> amount in units, or None."""
    from fany_graph.extraction.statement import parse_amount

    match = _AMOUNT_RE.search(text)
    if match is None:
        return None
    number = parse_amount(match.group(1))
    if number is None:
        return None
    return number * _AMOUNT_SCALE.get(match.group(2).lower(), 1e3)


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

    A note describes its own filing's figures, so a QUALIFIES target on the
    disclosure's document wins, then that document's revenue line, and only
    then a cross-document QUALIFIES target (e.g. a standalone notes file).
    """
    fn_ulid = str(disclosure.get("ulid", ""))
    doc = _source_doc(disclosure)
    by_ulid = {str(n.get("ulid", "")): n for n in line_items}
    # QUALIFIES edge: from=line item, to=disclosure (see LinkerGraph).
    targets = [
        by_ulid[str(e.get("from", ""))]
        for e in edges
        if e.get("type") == "QUALIFIES"
        and str(e.get("to", "")) == fn_ulid
        and str(e.get("from", "")) in by_ulid
        and by_ulid[str(e.get("from", ""))].get("canonical_ifrs") == "Revenue"
    ]
    same_doc = [t for t in targets if _source_doc(t) == doc]
    if same_doc:
        return same_doc[0]
    return by_doc_canon.get((doc, "Revenue")) or (targets[0] if targets else None)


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

    _attach_prior_values(line_items, updater)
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


def _attach_prior_values(line_items: list[dict[str, Any]], updater: _NodeUpdater) -> None:
    """Attach ``extra.prior_value`` from the same canonical one period earlier.

    Only fills items the parser left without a comparative (``_merge_extra``
    never overwrites), so a filing's own restated comparative wins over the
    figure an older report printed.
    """
    by_canon_period: dict[tuple[str, str], dict[str, Any]] = {}
    for li in line_items:
        canonical, period = str(li.get("canonical_ifrs") or ""), str(li.get("period") or "")
        if canonical and period:
            by_canon_period.setdefault((canonical, period), li)
    for (canonical, period), current in by_canon_period.items():
        if not period[:4].isdigit():
            continue
        prior_period = f"{int(period[:4]) - 1}{period[4:]}"
        prior = by_canon_period.get((canonical, prior_period))
        if prior is None or not isinstance(prior.get("value"), int | float):
            continue
        _merge_extra(current, "prior_value", float(prior["value"]), updater=updater)
        _merge_extra(current, "prior_period", prior_period, updater=updater)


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
        amount = _parse_amount(text)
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
    """Mark the operating-expense line a quantified one-off charge sits in.

    Fires only on a sentence that both names a one-off item (restructuring,
    impairment, non-recurring...) and states its amount, and records that
    amount as ``extra.one_off_amount``: the add-back is the disclosed charge,
    never the whole expense line. A filing that merely mentions "impairment
    testing" no longer turns its entire other-opex line into an add-back.
    """
    charges: dict[str, float] = {}
    for fn in disclosures:
        doc = _source_doc(fn)
        for sentence in re.split(r"(?<=[.;])\s+", _node_text(fn)):
            lowered = sentence.lower()
            if not any(kw in lowered for kw in _ONE_OFF_KEYWORDS):
                continue
            if any(word in lowered for word in _BELOW_EBITDA_WORDS):
                # "Amortisation and depreciation included impairments of EUR
                # 12.5 million" (Wirecard 2018): already below EBITDA.
                continue
            amount = _parse_amount(sentence)
            if doc and amount:
                charges[doc] = max(charges.get(doc, 0.0), amount)
    if not charges:
        return
    by_doc_expenses: dict[str, list[dict[str, Any]]] = {}
    for li in line_items:
        if str(li.get("canonical_ifrs") or "") not in _ONE_OFF_CANONICALS:
            continue
        if li.get("statement_kind") == "notes" or _source_doc(li) not in charges:
            continue
        by_doc_expenses.setdefault(_source_doc(li), []).append(li)
    for doc, expenses in by_doc_expenses.items():
        # Expenses are stored negative: the largest is the biggest magnitude.
        expenses.sort(key=lambda n: abs(float(n.get("value") or 0.0)), reverse=True)
        target = expenses[0]
        if charges[doc] > abs(float(target.get("value") or 0.0)):
            continue  # the charge cannot sit inside a smaller line
        _merge_extra(target, "one_off", True, updater=updater)
        _merge_extra(target, "one_off_amount", charges[doc], updater=updater)


__all__ = ["enrich_line_items"]
