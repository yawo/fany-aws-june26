"""No-op shim retained as an explicit M9 regression guard.

The disclosure + prior-period enrichment the rules engine + specialists
consume is now produced by the AGENTS_03 linker itself
(:mod:`fany_graph.linker.enrichment`, wired as the linker's
``enrich_line_items`` node). This file used to perform that enrichment
test-side; it is kept only as a no-op assertion that the linker already
attached the derived ``extra`` fields (``prior_value``,
``related_party_amount``, ``one_off``) so the M9 gate stays an explicit proof
that a production run no longer depends on a test-side helper (round-2 review
finding NEW-GAP-1).

The assertion is defensive, not load-bearing: if the linker's enrichment node
ever regresses, this surfaces the missing derived field loudly at the M9 gate
rather than silently dropping a PRD red flag.
"""

from __future__ import annotations

from typing import Any


def enrich_wirecard_slice(graph_slice: dict[str, Any]) -> dict[str, Any]:
    """Assert the linker already enriched the slice; no-op when it has.

    The AGENTS_03 linker's ``enrich_line_items`` node attaches
    ``extra.prior_value`` / ``extra.related_party_amount`` / ``extra.one_off``
    during the run. This shim confirms at least one derived field is present so
    a regression that drops the enrichment fails the M9 gate loudly.
    """
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    derived = [
        key
        for node in nodes
        if isinstance(node, dict)
        for key in ((node.get("extra") or {}) if isinstance(node.get("extra"), dict) else {})
        if key in {"prior_value", "related_party_amount", "one_off"}
    ]
    assert derived, (
        "AGENTS_03 linker did not enrich the Wirecard slice: expected at least "
        "one of extra.prior_value / related_party_amount / one_off on a line "
        "item (see fany_graph.linker.enrichment)."
    )
    return graph_slice


__all__ = ["enrich_wirecard_slice"]
