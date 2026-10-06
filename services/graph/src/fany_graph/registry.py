"""Graph write/read registry (AGENTS_02).

Wraps the schema validation + graph store + IFRS normaliser behind the
business logic the HTTP API exposes:
    - ``write_entity``       — strict-schema write of a node (+ optional edges).
    - ``query``              — server-side traversal for the read API.
    - ``normalise_ifrs``     — delegate to the IFRS normaliser.
    - ``link``               — write a cross-document edge (AGENTS_03).
    - ``find_by_provenance`` — idempotency lookup on (source, page, label).

The registry is storage-agnostic: tests inject an ``InMemoryGraphStore`` and a
data-root override so no live FalkorDB or external files are needed.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fany_graph.ids import deterministic_id
from fany_graph.ifrs import IFRSNormaliser, NormalisationResult
from fany_graph.schema import (
    EdgeType,
    NodeLabel,
    NodeProps,
    is_compatible,
    validate_edge,
    validate_node,
)
from fany_graph.store import GraphStore, InMemoryGraphStore

log = logging.getLogger("fany_graph.registry")


class DuplicateEntityError(Exception):
    """Raised when a write of an existing ULID carries a different payload."""


class GraphRegistry:
    """Owns the graph write/read workflows behind the API."""

    def __init__(
        self,
        store: GraphStore | None = None,
        ifrs: IFRSNormaliser | None = None,
        *,
        data_root: Any | None = None,
        llm_fallback: Any | None = None,
    ) -> None:
        self.store = store or InMemoryGraphStore()
        if ifrs is not None:
            self.ifrs = ifrs
        else:
            from pathlib import Path

            root = Path(data_root) if data_root is not None else None
            self.ifrs = IFRSNormaliser(
                data_root=root,
                llm_fallback=llm_fallback,
            )

    # ------------------------------------------------------------------ writes
    def write_entity(self, payload: dict[str, Any]) -> tuple[NodeProps, bool]:
        """Strict-schema write of a node.

        Returns ``(node, created)``. ``created`` is False when a node with the
        same ULID already exists (write-api success criterion: duplicate write
        of the same ULID returns the existing node rather than erroring).
        Raises ``ValueError`` on schema violations (write-api 422 path).
        """
        label = payload.get("label") or payload.get("node_label")
        if not label:
            raise ValueError("label (node label) is required")
        props = {k: v for k, v in payload.items() if k not in {"label", "node_label"}}
        node = validate_node(label, props)
        ulid = node.ulid
        if self.store.node_exists(ulid):
            existing = self.store.get_node(ulid)
            if existing is None:  # pragma: no cover - inconsistent store
                raise DuplicateEntityError(ulid)
            # Idempotent: same ULID + same label -> return existing.
            if existing.label == node.label:
                return existing, False
            raise DuplicateEntityError(f"ULID {ulid} already exists with label {existing.label!r}")
        # Provenance invariant for extracted entity types (AGENTS_03 enforces;
        # we only validate when the fields are present to stay permissive for
        # Company/ReportingPeriod nodes that AGENTS_03 writes as anchors).
        self.store.write_node(node)
        return node, True

    def write_chain(self, deal_id: str, company_name: str) -> NodeProps:
        """Write a Company → ReportingPeriod → Statement → LineItem chain.

        Convenience used by the schema/versioning tests and the success
        criterion "Writing a Company → ReportingPeriod → Statement → LineItem
        chain succeeds; reading it back returns the same structure."
        """
        company, _ = self.write_entity(
            {"label": NodeLabel.COMPANY, "deal_id": deal_id, "name": company_name}
        )
        period, _ = self.write_entity(
            {"label": NodeLabel.REPORTING_PERIOD, "deal_id": deal_id, "name": "FY2023"}
        )
        self.store.write_edge(company.ulid, period.ulid, EdgeType.REPORTS)
        statement, _ = self.write_entity(
            {
                "label": NodeLabel.STATEMENT,
                "deal_id": deal_id,
                "statement_kind": "pl",
                "name": "Profit or Loss FY2023",
            }
        )
        self.store.write_edge(period.ulid, statement.ulid, EdgeType.CONTAINS)
        line_item, _ = self.write_entity(
            {
                "label": NodeLabel.LINE_ITEM,
                "deal_id": deal_id,
                "name": "Revenue",
                "value": 1_000_000.0,
                "currency": "EUR",
                "canonical_ifrs": "Revenue",
                "reported_label": "Chiffre d'affaires",
                "ifrs_confidence": 1.0,
                "ifrs_rule_id": "fr.revenue.1",
                "jurisdiction": "FR",
                "source_document_ulid": "01J00000000000000000000001",
                "page": 4,
                "extractor_version": "fany-extract-0.1",
            }
        )
        self.store.write_edge(statement.ulid, line_item.ulid, EdgeType.CONTAINS)
        return company

    # -------------------------------------------------------------- AGENTS_03
    # Cross-document linker + provenance-idempotent writes. These let the
    # extraction service write LineItem / Footnote / Disclosure /
    # ManagementStatement / ExternalSignal nodes and QUALIFIES | CONTRADICTS |
    # EXPLAINS edges through the same strict-schema path AGENTS_02 owns.

    def link(
        self,
        from_ulid: str,
        to_ulid: str,
        edge_type: EdgeType | str,
        *,
        confidence: float | None = None,
        quote: str | None = None,
        evidence: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        """Write a cross-document edge (AGENTS_03).

        Idempotent on ``(from, to, edge_type)``: re-linking the same pair with
        the same relation type is a no-op (returns the existing edge key) so
        resuming a killed linker run never duplicates edges. ``edge_type`` may
        be an :class:`EdgeType` or its string value; only linker edge types
        (QUALIFIES | CONTRADICTS | EXPLAINS) and the structural REPORTS |
        CONTAINS | REFERS_TO are accepted so the schema stays strict.
        """
        edge = edge_type if isinstance(edge_type, EdgeType) else validate_edge(str(edge_type))
        props: dict[str, Any] = {}
        if confidence is not None:
            props["confidence"] = float(confidence)
        if quote is not None:
            props["quote"] = quote
        if evidence:
            props["evidence"] = evidence
        if extra:
            props.update(extra)
        return self.store.write_edge(from_ulid, to_ulid, edge, props=props)

    def find_by_provenance(
        self,
        *,
        source_document_ulid: str,
        page: int,
        label: NodeLabel | str,
        canonical_ifrs: str | None = None,
    ) -> NodeProps | None:
        """Return an extracted node matching ``(source_ulid, page, label)``.

        Idempotency key for the linker (AGENTS_03 success criterion: a resumed
        run does not re-write existing nodes). The optional ``canonical_ifrs``
        further disambiguates two line items on the same page (e.g. revenue and
        cost of sales both reported on page 4).
        """
        target_label = label.value if isinstance(label, NodeLabel) else str(label)
        seen: set[str] = set()
        for edge in self.store.edges_from(source_document_ulid, edge_type=None):
            seen.add(edge["to"])
        # The source document node itself plus anything SOURCED_FROM it.
        candidates: list[NodeProps] = []
        root = self.store.get_node(source_document_ulid)
        if root is not None and root.label.value == target_label:
            candidates.append(root)
        for ulid in seen:
            node = self.store.get_node(ulid)
            if node is not None and node.label.value == target_label:
                candidates.append(node)
        for node in candidates:
            if node.source_document_ulid != source_document_ulid:
                continue
            if node.page != page:
                continue
            if canonical_ifrs is not None and node.canonical_ifrs != canonical_ifrs:
                continue
            return node
        return None

    def write_extracted(self, payload: dict[str, Any]) -> tuple[NodeProps, bool]:
        """Strict-schema write of an extracted entity with provenance.

        Thin wrapper over :meth:`write_entity` that enforces the AGENTS_03
        provenance invariant for extracted entity types (LineItem, Footnote,
        Disclosure, ManagementStatement, ExternalSignal): every such node must
        carry ``source_document_ulid`` and ``page``. The ULID is derived
        deterministically from the provenance key when the caller does not
        supply one, so a resumed run re-writes the same node (idempotent).
        """
        label = payload.get("label") or payload.get("node_label")
        if label is None:
            raise ValueError("label (node label) is required")
        node_label = label if isinstance(label, NodeLabel) else NodeLabel(str(label))
        requires_provenance = node_label in _EXTRACTED_LABELS
        source = payload.get("source_document_ulid")
        page = payload.get("page")
        if requires_provenance:
            if not source:
                raise ValueError(f"{node_label.value} requires source_document_ulid")
            if page is None:
                raise ValueError(f"{node_label.value} requires page")
        # Deterministic ULID for idempotent re-writes (AGENTS_03 success
        # criterion: "idempotent on (source_ulid, page, label)").
        if not payload.get("ulid") and requires_provenance:
            canonical = payload.get("canonical_ifrs") or payload.get("name") or ""
            if node_label is NodeLabel.LINE_ITEM:
                # Two labels mapping to one canonical, or two periods of one
                # label, on the same page are distinct facts.
                canonical = f"{canonical}|{payload.get('reported_label') or ''}|{payload.get('period') or ''}"
            payload["ulid"] = deterministic_id(
                source=str(source),
                page=int(str(page)),
                label=node_label.value,
                canonical_ifrs=str(canonical),
            )
        node, created = self.write_entity(payload)
        return node, created

    # ------------------------------------------------------------------ enrich
    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool:
        """Merge ``extra`` additively into a node's free-form ``extra`` map.

        Owned by AGENTS_03: the cross-document linker enriches line items
        with disclosure-derived amounts (``prior_value``,
        ``related_party_amount``, ``one_off``) that the downstream rules
        (AGENTS_04) + specialists (AGENTS_06) consume. The merge is
        additive + idempotent: an existing key is never overwritten, so a
        resumed run never clobbers a derived field and the audit trail
        stays honest about what was reported vs derived.
        """
        return self.store.update_node_extra(ulid, extra)

    # ------------------------------------------------------------------ reads
    def query(
        self,
        *,
        deal_id: str | None = None,
        node_label: str | None = None,
        depth: int = 1,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Server-side graph traversal for the read API.

        Enforces a depth cap and never returns DB credentials (the store layer
        only returns node/edge dicts). Pagination via limit/offset.
        """
        depth = max(0, min(depth, self.MAX_DEPTH))
        limit = max(1, min(limit, self.MAX_LIMIT))
        offset = max(0, offset)
        result = self.store.query(
            deal_id=deal_id,
            node_label=node_label,
            depth=depth,
            limit=limit,
            offset=offset,
        )
        # The store layer only returns node/edge dicts; no DB credentials are
        # ever exposed to callers (read-api success criterion).
        result["depth"] = depth
        result["limit"] = limit
        result["offset"] = offset
        return result

    MAX_DEPTH = 5
    MAX_LIMIT = 500

    def deal_slice(self, deal_id: str, *, depth: int = 3) -> dict[str, Any]:
        """Every node of a deal, paged through ``MAX_LIMIT``.

        The engine must see the whole deal: one annual report is 600+ nodes,
        and a single 500-node page silently dropped the rest (footnotes and
        disclosures the text rules read).
        """
        return page_through(
            lambda offset: self.query(
                deal_id=deal_id, depth=depth, limit=self.MAX_LIMIT, offset=offset
            ),
            self.MAX_LIMIT,
        )

    # ------------------------------------------------------------------ ifrs
    def normalise_ifrs(
        self, reported_label: str, jurisdiction: str, statement: str
    ) -> NormalisationResult:
        return self.ifrs.normalise(reported_label, jurisdiction, statement)

    # ------------------------------------------------------------------ misc
    def count(self) -> int:
        return self.store.count()

    def is_version_compatible(self, schema_version: str) -> bool:
        return is_compatible(schema_version)


_EXTRACTED_LABELS: frozenset[NodeLabel] = frozenset(
    {
        NodeLabel.LINE_ITEM,
        NodeLabel.FOOTNOTE,
        NodeLabel.DISCLOSURE,
        NodeLabel.MANAGEMENT_STATEMENT,
        NodeLabel.EXTERNAL_SIGNAL,
    }
)


def page_through(fetch: Callable[[int], dict[str, Any]], limit: int) -> dict[str, Any]:
    """Merge ``fetch(offset)`` pages until a short page (``total`` is not
    reliable across stores)."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    offset = 0
    while True:
        page = fetch(offset)
        for node in page.get("nodes", []):
            nodes.setdefault(str(node.get("ulid")), node)
        for edge in page.get("edges", []):
            edges.setdefault(
                (str(edge.get("from")), str(edge.get("to")), str(edge.get("type"))), edge
            )
        if len(page.get("nodes", [])) < limit:
            break
        offset += limit
    return {
        "nodes": list(nodes.values()),
        "edges": list(edges.values()),
        "count": len(nodes),
        "total": len(nodes),
    }
