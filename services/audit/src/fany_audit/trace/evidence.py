"""Evidence resolver (AGENTS_20 — "Show Me Why").

``GET /evidence/{adjustment_id}`` is the drill-down the portal renders on click:
the rule that fired (+ version + confidence) and the source citations
(``{document_id, page, bbox, quote}``) behind a number. It is a curated view
over the existing provenance trace (AGENTS_08) — no new storage, no new
traversal. AGENTS_21 citations and AGENTS_22 meeting-pack footnotes reuse the
same ``Evidence`` contract.
"""

from __future__ import annotations

from typing import Any

from fany_config import Evidence, EvidenceSourceRef

from fany_audit.trace.walker import ProvenanceWalker


def _rule_field(row: dict[str, Any], *names: str) -> Any:
    """Read a field that may sit top-level or inside the ``extra`` bucket."""
    extra = row.get("extra") or {}
    for name in names:
        if row.get(name) is not None:
            return row[name]
        if extra.get(name) is not None:
            return extra[name]
    return None


def resolve_evidence(walker: ProvenanceWalker, adjustment_id: str) -> Evidence:
    """Assemble the evidence card for one adjustment/flag ULID.

    Rule metadata comes from the ``rule.fired`` audit event that produced the
    entity; source citations come from every chain hop that cites a document
    page or verbatim quote. Deduplicated on ``(document_id, page, quote)`` so
    the panel does not repeat the same footnote.
    """
    trace = walker.trace(adjustment_id)

    rule_id: str | None = None
    rule_version: str | None = None
    confidence: float | None = None
    for row in trace.audit_events:
        if row.get("event") == "rule.fired" or _rule_field(row, "rule_id"):
            rule_id = rule_id or _rule_field(row, "rule_id")
            rule_version = rule_version or _rule_field(row, "rule_version", "rules_version")
            if confidence is None and row.get("confidence") is not None:
                confidence = row["confidence"]

    # Fall back to the queried node's own confidence (the adjustment carries it).
    if confidence is None and trace.chain:
        confidence = trace.chain[0].confidence

    refs: list[EvidenceSourceRef] = []
    seen: set[tuple[str, int | None, str | None]] = set()
    for node in trace.chain:
        doc_id = node.source_document_ulid or (node.ulid if node.kind == "SourceDocument" else None)
        if doc_id is None:
            continue
        if node.page is None and node.quote is None and node.bbox is None:
            # A bare document reference with no locator is not useful evidence.
            if node.kind != "SourceDocument":
                continue
        key = (doc_id, node.page, node.quote)
        if key in seen:
            continue
        seen.add(key)
        refs.append(
            EvidenceSourceRef(
                document_id=doc_id,
                page=node.page,
                bbox=node.bbox,
                quote=node.quote,
            )
        )

    return Evidence(
        adjustment_id=adjustment_id,
        deal_id=trace.deal_id,
        rule_id=rule_id,
        rule_version=rule_version,
        confidence=confidence,
        source_refs=refs,
    )


__all__ = ["resolve_evidence"]
