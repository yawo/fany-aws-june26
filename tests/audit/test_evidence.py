"""test_evidence: adjustment -> evidence card (AGENTS_20 "Show Me Why").

``GET /evidence/{adjustment_id}`` returns the rule that fired (+ version +
confidence) and the source citations ``{document_id, page, bbox, quote}`` behind
a number — the drill-down the portal renders on click. It is a curated view over
the provenance trace (AGENTS_08), so it reuses the same seeded chain.
"""

from __future__ import annotations

from typing import Any

from fany_audit import InMemoryAuditStore, ProvenanceWalker, create_app
from fany_audit.trace import resolve_evidence
from fastapi.testclient import TestClient

from tests.audit.test_trace import (
    ADJUSTMENT,
    DEAL,
    DOC,
    LINE_ITEM,
    RULE_ID,
    _seed_extraction_chain,
)


class _StubGraph:
    """Graph client that enriches nodes with page/bbox/quote (like production)."""

    def get_node(self, ulid: str) -> dict[str, Any] | None:
        if ulid == LINE_ITEM:
            return {
                "label": "LineItem",
                "reported_label": "Operating expenses",
                "source_document_ulid": DOC,
                "page": 4,
                "bbox": [10.0, 20.0, 30.0, 40.0],
                "quote": "Restructuring charge of 250",
                "ifrs_confidence": 1.0,
            }
        if ulid == DOC:
            return {"label": "SourceDocument", "name": "annual_report.pdf"}
        return None


def test_evidence_carries_rule_and_source_refs() -> None:
    store = InMemoryAuditStore()
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=_StubGraph())  # type: ignore[arg-type]

    ev = resolve_evidence(walker, ADJUSTMENT)

    assert ev.adjustment_id == ADJUSTMENT
    assert ev.deal_id == DEAL
    assert ev.rule_id == RULE_ID
    assert ev.rule_version == "1.0.0"
    assert ev.confidence is not None
    # Source citation carries the page + highlight region + verbatim quote.
    ref = next(r for r in ev.source_refs if r.document_id == DOC)
    assert ref.page == 4
    assert ref.bbox == (10.0, 20.0, 30.0, 40.0)
    assert ref.quote == "Restructuring charge of 250"


def test_evidence_endpoint() -> None:
    store = InMemoryAuditStore()
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=_StubGraph())  # type: ignore[arg-type]
    client = TestClient(create_app(store=store, walker=walker))

    r = client.get(f"/evidence/{ADJUSTMENT}")
    assert r.status_code == 200
    body = r.json()
    assert body["rule_id"] == RULE_ID
    assert any(ref["document_id"] == DOC and ref["page"] == 4 for ref in body["source_refs"])


def test_evidence_unknown_entity_is_empty_but_valid() -> None:
    store = InMemoryAuditStore()
    walker = ProvenanceWalker(store)
    ev = resolve_evidence(walker, "01J0UNKNOWN00000000000000XX")
    assert ev.rule_id is None
    assert ev.source_refs == []
