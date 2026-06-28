"""Provenance trace walker (AGENTS_08).

``GET /audit/trace/{entity_ulid}`` walks the audit trail + graph edges from a
queried entity (a reported number) back to the source documents + page/bbox
that produced it. This is the PRD "every number is defensible back to a source"
query (Layer 3 audit trail).

The walker is storage-agnostic: it reads from the append-only audit store
(AGENTS_08) and an optional graph client (AGENTS_02). When the graph client is
absent (hermetic tests), the chain is built from audit rows alone — every
extraction decision already cites its source refs in the trail, so the chain
is complete without a live graph.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol, runtime_checkable

from fany_config import ProvenanceNode, ProvenanceTrace

from fany_audit.store import AuditStore

log = logging.getLogger("fany_audit.trace")


@runtime_checkable
class GraphClient(Protocol):
    """Minimal graph read contract for provenance traversal.

    ``get_node(ulid)`` returns the node's properties (canonical_ifrs, value,
    source_document_ulid, page, bbox, ...). AGENTS_02 owns the real client;
    hermetic tests inject a dict-backed stub.
    """

    def get_node(self, ulid: str) -> dict[str, Any] | None: ...


class NullGraphClient:
    """No-op graph client (audit-trail-only trace for hermetic tests)."""

    def get_node(self, ulid: str) -> dict[str, Any] | None:
        return None


class ProvenanceWalker:
    """Walks audit events + graph edges from an entity back to source docs.

    The trace is a DAG rendered as an ordered chain: the queried entity first,
    then every hop (extraction decision, rule firing, adjustment) that produced
    or qualified it, terminating at source-document nodes. SLA: ≤2s for a single
    entity on the demo dataset (AGENTS_08 success criterion).
    """

    def __init__(self, store: AuditStore, graph: GraphClient | None = None) -> None:
        self._store = store
        self._graph = graph or NullGraphClient()

    def trace(self, entity_ulid: str, *, max_depth: int = 32) -> ProvenanceTrace:
        chain: list[ProvenanceNode] = []
        source_docs: list[ProvenanceNode] = []
        audit_rows: list[dict[str, Any]] = []
        visited: set[str] = set()

        frontier: list[tuple[str, str]] = [(entity_ulid, "query")]
        depth = 0
        queried_any = False
        while frontier and depth < max_depth:
            next_frontier: list[tuple[str, str]] = []
            for ulid, via in frontier:
                if ulid in visited:
                    continue
                visited.add(ulid)
                # Only emit a node when there is *evidence* for it: either the
                # audit trail references it or the graph client knows about it.
                # An unknown entity (no events, no graph node) yields an empty
                # chain so the trace is honest about what is defensible.
                events = self._store.events_for_entity(ulid)
                graph_node = self._graph.get_node(ulid)
                if not events and graph_node is None:
                    if not queried_any:
                        # The query root itself has no evidence -> empty chain.
                        pass
                    continue
                queried_any = True
                node = self._node_for(ulid, via, graph_node)
                if node.kind == "SourceDocument":
                    source_docs.append(node)
                    chain.append(node)
                    continue
                chain.append(node)
                for event in events:
                    audit_rows.append(event.to_audit_row())
                    for ref in self._refs_for_event(event, ulid):
                        if ref and ref not in visited:
                            next_frontier.append((ref, event.event.value))
                # Fall back to the graph's outgoing edges when the audit trail
                # does not cite further refs (e.g. a pure graph query).
                if not events and graph_node:
                    for ref in graph_node.get("source_refs", []) or []:
                        if ref and ref not in visited:
                            next_frontier.append((ref, "graph.edge"))
            frontier = next_frontier
            depth += 1

        deal_id = chain[0].source_document_ulid if False else None
        # Derive deal_id from the first audit event that carries one.
        for row in audit_rows:
            if row.get("deal_id"):
                deal_id = row["deal_id"]
                break

        return ProvenanceTrace(
            entity_ulid=entity_ulid,
            deal_id=deal_id,
            chain=chain,
            source_documents=source_docs,
            audit_events=audit_rows,
        )

    def _node_for(
        self, ulid: str, via: str, graph_node: dict[str, Any] | None = None
    ) -> ProvenanceNode:
        if graph_node is None:
            graph_node = self._graph.get_node(ulid)
        if graph_node:
            return ProvenanceNode(
                ulid=ulid,
                kind=str(graph_node.get("label") or graph_node.get("kind") or "Entity"),
                label=graph_node.get("reported_label") or graph_node.get("name"),
                source_document_ulid=graph_node.get("source_document_ulid"),
                page=graph_node.get("page"),
                bbox=(
                    tuple(graph_node["bbox"])
                    if isinstance(graph_node.get("bbox"), list | tuple)
                    and len(graph_node.get("bbox", [])) == 4
                    else None
                ),
                quote=graph_node.get("quote") or graph_node.get("text"),
                source_refs=list(graph_node.get("source_refs", []) or []),
                via=via,
                confidence=graph_node.get("confidence") or graph_node.get("ifrs_confidence"),
                extra={
                    k: v
                    for k, v in graph_node.items()
                    if k
                    not in {
                        "label",
                        "kind",
                        "reported_label",
                        "name",
                        "source_document_ulid",
                        "page",
                        "bbox",
                        "quote",
                        "source_refs",
                        "confidence",
                        "ifrs_confidence",
                    }
                },
            )
        return ProvenanceNode(ulid=ulid, kind="Entity", via=via)

    def _refs_for_event(self, event: Any, current_ulid: str) -> list[str]:
        """Return the upstream refs an audit event points at.

        For a rule firing, the upstream is the input_ref (the entity read).
        For an extraction, it is the source_document_ulid in source_refs. We
        exclude the current entity so the walk terminates.
        """
        refs: list[str] = []
        if event.input_ref and event.input_ref != current_ulid:
            refs.append(event.input_ref)
        for ref in event.source_refs:
            if ref and ref != current_ulid and ref not in refs:
                refs.append(ref)
        return refs


__all__ = ["GraphClient", "NullGraphClient", "ProvenanceWalker"]
