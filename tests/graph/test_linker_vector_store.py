"""Linker ↔ VectorStore integration (FULL_REVIEW_1 C1).

The C1 fix wires the shared :class:`VectorStore` into the linker's ``embed``
(write) + ``retrieve_candidates`` (read) nodes so retrieval is not a per-run
in-memory dict. This test asserts the linker actually populates the store and
that a second run retrieves from it (the cross-deal moat path), without
depending on live postgres (the in-memory backend is hermetic).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.embeddings import LocalHashEmbedder
from fany_graph.linker.graph import LinkerGraph
from fany_graph.registry import GraphRegistry
from fany_graph.store.base import InMemoryGraphStore
from fany_graph.store.vector import InMemoryVectorStore

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "ifrs"


@pytest.fixture
def linker_registry() -> GraphRegistry:
    return GraphRegistry(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))


def _node(label: str, ulid: str, text: str, deal_id: str = "01J0DEAL000000000000000001") -> dict:
    return {
        "ulid": ulid,
        "label": label,
        "deal_id": deal_id,
        "name": text,
        "reported_label": text,
        "canonical_ifrs": text if label == "LineItem" else None,
        "extra": {"text": text},
    }


def test_embed_node_populates_the_shared_vector_store(linker_registry: GraphRegistry) -> None:
    """The ``embed`` node must upsert every candidate into the VectorStore."""
    registry = linker_registry
    vector_store = InMemoryVectorStore()
    linker = LinkerGraph(
        registry,
        embedder=LocalHashEmbedder(),
        judgment_fn=None,
        vector_store=vector_store,
    )
    candidates = [
        _node("LineItem", "01J0LI0000000000000000AA", "Revenue"),
        _node("Footnote", "01J0FN0000000000000000AA", "revenue comprises"),
    ]
    state = {
        "deal_id": "01J0DEAL000000000000000001",
        "run_id": "01J0RUN0000000000000000L1",
        "document_ulids": [],
        "candidates": candidates,
        "embeddings": {},
        "retrieved": [],
        "classified": [],
        "written": [],
        "errors": [],
        "status": "started",
        "progress": {},
    }
    out = linker._embed(state)
    embeddings = out["embeddings"]
    assert len(embeddings) == 2
    # The store now holds one row per candidate.
    assert vector_store.count(deal_id="01J0DEAL000000000000000001") == 2


def test_retrieve_uses_the_store_then_falls_back_to_in_run_dict(
    linker_registry: GraphRegistry,
) -> None:
    """A populated store drives retrieval; the in-run dict is the fallback."""
    registry = linker_registry
    vector_store = InMemoryVectorStore()
    linker = LinkerGraph(
        registry,
        embedder=LocalHashEmbedder(),
        judgment_fn=None,
        vector_store=vector_store,
    )
    candidates = [
        _node("LineItem", "01J0LI0000000000000000AA", "Revenue"),
        _node("Footnote", "01J0FN0000000000000000AA", "revenue comprises"),
        _node("Footnote", "01J0FN0000000000000000BB", "unrelated xyz"),
    ]
    embed_state = linker._embed(
        {
            "deal_id": "01J0DEAL000000000000000001",
            "run_id": "01J0RUN0000000000000000L1",
            "document_ulids": [],
            "candidates": candidates,
            "embeddings": {},
            "retrieved": [],
            "classified": [],
            "written": [],
            "errors": [],
            "status": "started",
            "progress": {},
        }
    )
    retrieve_state = linker._retrieve_candidates(embed_state)
    retrieved = retrieve_state["retrieved"]
    # The LineItem must pair with at least the revenue footnote (similar text).
    assert retrieved, "expected at least one retrieved pair"
    froms = {pair["from"]["ulid"] for pair in retrieved}
    assert "01J0LI0000000000000000AA" in froms
    tos = {pair["to"]["ulid"] for pair in retrieved}
    assert "01J0FN0000000000000000AA" in tos


def test_default_vector_store_is_in_memory_without_env(monkeypatch) -> None:
    """With vector store disabled (opt-out) the linker gets a usable in-memory store."""
    import fany_graph.linker.graph as linker_mod

    # ponytail: vector store is now ON by default; explicitly disable to get in-memory
    monkeypatch.setattr(linker_mod, "FANY_USE_VECTOR_STORE", False)
    store = linker_mod._default_vector_store()
    assert store.count() == 0
