"""test_trace: line item -> full provenance chain (AGENTS_08).

AGENTS_08 success criterion: ``GET /audit/trace/{line_item_ulid}`` returns the
full chain from reported number -> IFRS normalisation -> rule fired ->
adjustment -> agent rationale -> source quote.
"""

from __future__ import annotations

from typing import Any

from fany_audit.trace import NullGraphClient, ProvenanceWalker
from fany_config import AuditEvent, AuditEventType

DEAL = "01J0DEAL000000000000000001"
DOC = "01J0DOC000000000000000001"
LINE_ITEM = "01J0LI00000000000000LI01"
ADJUSTMENT = "01J0ADJ00000000000000AD01"
FLAG = "01J0FLG00000000000000FL01"
RULE_ID = "cfi.expense.add_back.one_off"


def _seed_extraction_chain(store: Any) -> None:
    """Seed the audit trail for a reported number -> source document."""
    # 1. Document ingested (AGENTS_01).
    store.append(
        AuditEvent(
            ts="2026-06-27T00:00:00+00:00",
            event=AuditEventType.DOCUMENT_INGESTED,
            actor="fany-ingestion",
            deal_id=DEAL,
            extractor_version="fany-ingest-0.1",
            output_ref=DOC,
            source_refs=[DOC],
            extra={"filename": "annual_report.pdf"},
        )
    )
    # 2. Line item extracted with IFRS normalisation (AGENTS_03).
    store.append(
        AuditEvent(
            ts="2026-06-27T00:00:01+00:00",
            event=AuditEventType.ENTITY_EXTRACTED,
            actor="fany-graph",
            deal_id=DEAL,
            extractor_version="fany-extract-0.2",
            input_ref=DOC,
            output_ref=LINE_ITEM,
            source_refs=[DOC],
            confidence=1.0,
            extra={"canonical_ifrs": "OperatingExpense", "page": 4, "value": 250000.0},
        )
    )
    store.append(
        AuditEvent(
            ts="2026-06-27T00:00:02+00:00",
            event=AuditEventType.IFRS_NORMALISED,
            actor="fany-graph",
            deal_id=DEAL,
            extractor_version="fany-extract-0.2",
            input_ref=LINE_ITEM,
            output_ref=LINE_ITEM,
            source_refs=[DOC],
            confidence=1.0,
            extra={"canonical_ifrs": "OperatingExpense", "via": "deterministic"},
        )
    )
    # 3. Rule fired producing an adjustment (AGENTS_04).
    store.append(
        AuditEvent(
            ts="2026-06-27T00:00:03+00:00",
            event=AuditEventType.RULE_FIRED,
            actor="fany-rules",
            deal_id=DEAL,
            rules_version="1.0.0",
            input_ref=LINE_ITEM,
            output_ref=ADJUSTMENT,
            source_refs=[LINE_ITEM, DOC],
            confidence=0.9,
            extra={"rule_id": RULE_ID, "rule_version": "1.0.0", "delta_amount": -250000.0},
        )
    )
    # 4. Agent produced rationale citing the adjustment (AGENTS_05/06).
    store.append(
        AuditEvent(
            ts="2026-06-27T00:00:04+00:00",
            event=AuditEventType.AGENT_COMPLETED,
            actor="fany-agents",
            deal_id=DEAL,
            agent_version="fany-agents-0.1",
            rules_version="1.0.0",
            input_ref=ADJUSTMENT,
            output_ref=ADJUSTMENT,
            source_refs=[ADJUSTMENT, LINE_ITEM],
            confidence=0.85,
            extra={"agent_name": "expense", "rationale": "one-off restructuring charge"},
        )
    )


def test_trace_from_line_item_reaches_source_document(store) -> None:
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=NullGraphClient())
    trace = walker.trace(LINE_ITEM)
    chain_ulids = [n.ulid for n in trace.chain]
    # Chain starts at the queried entity.
    assert trace.entity_ulid == LINE_ITEM
    assert chain_ulids[0] == LINE_ITEM
    # ...reaches the adjustment + the source document.
    assert ADJUSTMENT in chain_ulids
    assert DOC in chain_ulids
    assert trace.deal_id == DEAL
    # Every audit event traversed is returned for full defensible evidence.
    assert len(trace.audit_events) >= 4
    event_kinds = {row["event"] for row in trace.audit_events}
    assert "entity.extracted" in event_kinds
    assert "ifrs.normalised" in event_kinds
    assert "rule.fired" in event_kinds
    assert "agent.completed" in event_kinds


def test_trace_from_adjustment_walks_back_to_source(store) -> None:
    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=NullGraphClient())
    trace = walker.trace(ADJUSTMENT)
    chain_ulids = [n.ulid for n in trace.chain]
    assert chain_ulids[0] == ADJUSTMENT
    assert LINE_ITEM in chain_ulids
    assert DOC in chain_ulids


def test_trace_for_unknown_entity_returns_empty_chain(store) -> None:
    walker = ProvenanceWalker(store, graph=NullGraphClient())
    trace = walker.trace("01J0UNKNOWN00000000000000XX")
    assert trace.chain == []
    assert trace.source_documents == []


def test_trace_endpoint_returns_chain(store, client) -> None:
    _seed_extraction_chain(store)
    r = client.get(f"/audit/trace/{LINE_ITEM}")
    assert r.status_code == 200
    body = r.json()
    assert body["entity_ulid"] == LINE_ITEM
    assert body["deal_id"] == DEAL
    assert len(body["chain"]) >= 2
    assert body["chain"][0]["ulid"] == LINE_ITEM
    assert any(n["ulid"] == DOC for n in body["chain"])


def test_trace_graph_client_enriches_nodes(store) -> None:
    """When a graph client is wired, node properties come from the graph."""

    class StubGraph:
        def get_node(self, ulid: str) -> dict[str, Any] | None:
            if ulid == LINE_ITEM:
                return {
                    "label": "LineItem",
                    "reported_label": "Operating expenses",
                    "canonical_ifrs": "OperatingExpense",
                    "value": 250000.0,
                    "source_document_ulid": DOC,
                    "page": 4,
                    "bbox": [10.0, 20.0, 30.0, 40.0],
                    "ifrs_confidence": 1.0,
                }
            if ulid == DOC:
                return {"label": "SourceDocument", "name": "annual_report.pdf"}
            return None

    _seed_extraction_chain(store)
    walker = ProvenanceWalker(store, graph=StubGraph())  # type: ignore[arg-type]
    trace = walker.trace(LINE_ITEM)
    line_node = next(n for n in trace.chain if n.ulid == LINE_ITEM)
    assert line_node.kind == "LineItem"
    assert line_node.page == 4
    assert line_node.source_document_ulid == DOC
    assert line_node.bbox == (10.0, 20.0, 30.0, 40.0)
    doc_node = next(n for n in trace.chain if n.ulid == DOC)
    assert doc_node.kind == "SourceDocument"
