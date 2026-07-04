"""Provenance chain contract for ``GET /audit/trace/{entity_ulid}`` (AGENTS_08).

The "every number is defensible back to a source" query: given an entity ULID
(an ``Adjustment``, ``Flag``, ``LineItem``, ...), walk the audit trail + graph
edges back to the source documents + page/bbox that produced it, within SLA
(AGENTS_08: ≤2s for a single entity on the demo dataset).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ProvenanceNode(BaseModel):
    """One hop in a provenance chain.

    ``kind`` is the entity type (LineItem, Footnote, Adjustment, Flag,
    SourceDocument, ...). ``source_refs`` carries the ULIDs this hop depends on
    so a client can render the chain as a DAG, not just a list.
    """

    ulid: str
    kind: str
    label: str | None = None
    source_document_ulid: str | None = None
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    quote: str | None = Field(
        default=None, description="Verbatim text span when the hop is a quote extraction."
    )
    source_refs: list[str] = Field(default_factory=list)
    via: str = Field(..., description="How this hop was reached (audit event kind or edge type).")
    confidence: float | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ProvenanceTrace(BaseModel):
    """Full provenance chain for one entity (``GET /audit/trace/{entity_ulid}``)."""

    entity_ulid: str
    deal_id: str | None = None
    chain: list[ProvenanceNode] = Field(
        default_factory=list,
        description="Ordered from the queried entity back to source documents.",
    )
    source_documents: list[ProvenanceNode] = Field(
        default_factory=list, description="Terminal source-document nodes reached."
    )
    audit_events: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Raw audit rows traversed (for full defensible evidence).",
    )


class EvidenceSourceRef(BaseModel):
    """One `{document_id, page, bbox, quote}` citation (AGENTS_20 "show me why").

    This is the drill-down contract every cited number resolves to: which
    document, which page, the highlight region, and the verbatim source span.
    ``AGENTS_21`` citations and ``AGENTS_22`` meeting-pack footnotes reuse it.
    """

    document_id: str
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    quote: str | None = None


class Evidence(BaseModel):
    """Evidence card for a single adjustment/flag (``GET /evidence/{id}``).

    The rule that fired (+ version + confidence) on top; the source citations
    below. Assembled from the provenance trace — no new storage, just the
    defensible view the portal renders on click.
    """

    adjustment_id: str
    deal_id: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    confidence: float | None = None
    source_refs: list[EvidenceSourceRef] = Field(default_factory=list)


__all__ = [
    "Evidence",
    "EvidenceSourceRef",
    "ProvenanceNode",
    "ProvenanceTrace",
]
