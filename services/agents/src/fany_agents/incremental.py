"""Incremental re-run blast-radius heuristic (AGENTS_23).

When a data room drips new documents, re-running everything from scratch is the
drudgery the partner pays to eliminate. This module answers "given the document
types that changed, which specialists must re-run?" and prunes the graph slice
to just those specialists' inputs — so a two-document drip does not re-run all
five agents.

# ponytail: blast-radius heuristic = document-type -> agent map; swap in
# graph-reachability pruning if the map proves too coarse. Falls back to a full
# re-run when too many document types change (correctness beats cleverness).
"""

from __future__ import annotations

from typing import Any

from fany_agents.router.graph import CANONICAL_TO_SPECIALIST, RouterGraph

#: Document type -> specialists whose inputs it feeds.
DOC_TYPE_TO_SPECIALISTS: dict[str, set[str]] = {
    "income_statement": {"expense", "revenue"},
    "profit_and_loss": {"expense", "revenue"},
    "balance_sheet": {"balance_sheet", "working_capital"},
    "cash_flow": {"working_capital"},
    "annual_report": {"expense", "revenue", "balance_sheet", "working_capital", "management"},
    "management_accounts": {"management", "expense"},
    "board_minutes": {"management"},
    "contract": {"revenue", "management"},
}

#: If more than this many document types change, just re-run everything.
FULL_RERUN_THRESHOLD = 3


def _specialists_for_node(node: dict[str, Any]) -> set[str]:
    """All specialists the router would route this LineItem to.

    Reuses the router's *authoritative* routing (statement-kind AND canonical
    IFRS name) rather than a shadow copy, so the incremental pruner can never
    drop a line item a full run would have fed to an affected specialist.
    """
    routed = set(RouterGraph._specialists_for_statement(str(node.get("statement_kind") or "")))
    canonical = str(node.get("canonical_ifrs") or "")
    if canonical in CANONICAL_TO_SPECIALIST:
        routed.add(CANONICAL_TO_SPECIALIST[canonical])
    return routed


def blast_radius(
    changed_document_types: list[str], *, threshold: int = FULL_RERUN_THRESHOLD
) -> set[str] | None:
    """Specialists that must re-run for the changed document types.

    Returns ``None`` to signal a full re-run — either the blast radius is too
    wide (more than ``threshold`` types changed) or a changed type is unmapped
    (unknown impact -> be safe, re-run everything).
    """
    if len(set(changed_document_types)) > threshold:
        return None
    affected: set[str] = set()
    for doc_type in changed_document_types:
        mapped = DOC_TYPE_TO_SPECIALISTS.get(doc_type)
        if mapped is None:
            return None  # unknown document type -> conservative full re-run
        affected |= mapped
    return affected


def filter_slice_to_specialists(
    graph_slice: dict[str, Any], specialists: set[str]
) -> dict[str, Any]:
    """Keep only the graph nodes the given specialists consume.

    LineItems are kept when their statement kind routes to an affected
    specialist; management/external nodes are kept only when ``management`` is
    affected. Non-node structure (edges) is preserved as-is.
    """
    nodes = graph_slice.get("nodes", []) if isinstance(graph_slice, dict) else []
    kept: list[Any] = []
    for node in nodes:
        if not isinstance(node, dict):
            kept.append(node)
            continue
        label = str(node.get("label") or "")
        if label in ("ManagementStatement", "ExternalSignal"):
            if "management" in specialists:
                kept.append(node)
            continue
        if label == "LineItem":
            if _specialists_for_node(node) & specialists:
                kept.append(node)
            continue
        kept.append(node)  # documents, companies, etc. pass through
    return {**graph_slice, "nodes": kept}


__all__ = [
    "DOC_TYPE_TO_SPECIALISTS",
    "FULL_RERUN_THRESHOLD",
    "blast_radius",
    "filter_slice_to_specialists",
]
