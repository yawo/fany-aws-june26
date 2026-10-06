"""The engine reads a whole deal, not its first 500 nodes.

One real annual report is 600+ nodes; a single ``limit=500`` page silently
dropped the rest (the footnotes and disclosures the text rules read).
"""

from __future__ import annotations

from fany_config import new_id
from fany_graph.registry import GraphRegistry
from fany_graph.schema import validate_node
from fany_graph.store import InMemoryGraphStore


def test_deal_slice_returns_every_node_past_one_page() -> None:
    registry = GraphRegistry(store=InMemoryGraphStore())
    deal = str(new_id())
    for i in range(GraphRegistry.MAX_LIMIT + 37):
        registry.store.write_node(
            validate_node(
                "LineItem",
                {
                    "ulid": str(new_id()),
                    "deal_id": deal,
                    "name": f"line {i}",
                    "value": float(i),
                    "currency": "EUR",
                    "statement_kind": "pl",
                    "reported_label": f"line {i}",
                    "source_document_ulid": str(new_id()),
                    "page": 1,
                    "extractor_version": "test",
                },
            )
        )
    assert len(registry.query(deal_id=deal, depth=3, limit=500)["nodes"]) == 500
    assert len(registry.deal_slice(deal)["nodes"]) == GraphRegistry.MAX_LIMIT + 37
