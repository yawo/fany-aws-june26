"""Vector store: pgvector contract for the cross-document linker (FULL_REVIEW_1 C1).

The hermetic test exercises the in-memory backend (no live postgres); the
pgvector backend is gated by ``REQUIRES_INFRA=1`` against the live container
(which mounts ``infra/init/embeddings_schema.sql`` via the compose init volume).
"""

from __future__ import annotations

import os

import pytest
from fany_graph.store.vector import (
    InMemoryVectorStore,
    build_vector_store,
)


def test_build_vector_store_defaults_to_in_memory_without_dsn() -> None:
    store = build_vector_store(dsn=None)
    assert isinstance(store, InMemoryVectorStore)


def test_upsert_and_retrieve_returns_most_similar_first() -> None:
    store = InMemoryVectorStore()
    store.upsert(
        ulid="01J0EMB0000000000000000A",
        deal_id="01J0DEAL000000000000000001",
        node_ulid="01J0LI0000000000000000AA",
        embedding=[1.0, 0.0, 0.0],
        model_version="bge-small-en-v1.5",
    )
    store.upsert(
        ulid="01J0EMB0000000000000000B",
        deal_id="01J0DEAL000000000000000001",
        node_ulid="01J0LI0000000000000000BB",
        embedding=[0.0, 1.0, 0.0],
        model_version="bge-small-en-v1.5",
    )
    results = store.retrieve([1.0, 0.0, 0.0], limit=2)
    assert len(results) == 2
    assert results[0]["node_ulid"] == "01J0LI0000000000000000AA"
    assert results[0]["similarity"] > results[1]["similarity"]


def test_retrieve_filters_by_deal_id() -> None:
    store = InMemoryVectorStore()
    store.upsert(
        ulid="01J0EMB0000000000000000C",
        deal_id="01J0DEAL000000000000000001",
        node_ulid="01J0LI0000000000000000CC",
        embedding=[1.0, 0.0],
        model_version="bge-small-en-v1.5",
    )
    store.upsert(
        ulid="01J0EMB0000000000000000D",
        deal_id="01J0DEAL000000000000000002",
        node_ulid="01J0LI0000000000000000DD",
        embedding=[1.0, 0.0],
        model_version="bge-small-en-v1.5",
    )
    # Filtered to deal 1: only one node.
    results = store.retrieve([1.0, 0.0], deal_id="01J0DEAL000000000000000001")
    assert len(results) == 1
    assert results[0]["deal_id"] == "01J0DEAL000000000000000001"
    # Unfiltered: both deals (cross-deal moat path).
    assert len(store.retrieve([1.0, 0.0])) == 2


def test_upsert_is_idempotent_by_ulid() -> None:
    store = InMemoryVectorStore()
    store.upsert(
        ulid="01J0EMB0000000000000000E",
        deal_id="d1",
        node_ulid="n1",
        embedding=[1.0, 0.0],
        model_version="v1",
    )
    store.upsert(
        ulid="01J0EMB0000000000000000E",
        deal_id="d1",
        node_ulid="n1",
        embedding=[0.0, 1.0],
        model_version="v2",
    )
    assert store.count() == 1
    results = store.retrieve([0.0, 1.0])
    assert results[0]["model_version"] == "v2"


def test_count_filters_by_deal() -> None:
    store = InMemoryVectorStore()
    store.upsert(
        ulid="01J0EMB0000000000000000F",
        deal_id="d1",
        node_ulid="n1",
        embedding=[1.0],
        model_version="v1",
    )
    store.upsert(
        ulid="01J0EMB000000000000000G",
        deal_id="d2",
        node_ulid="n2",
        embedding=[1.0],
        model_version="v1",
    )
    assert store.count() == 2
    assert store.count(deal_id="d1") == 1


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_pgvector_store_schema_present() -> None:
    from fany_config import get_settings
    from fany_graph.store.vector import PgvectorVectorStore

    settings = get_settings()
    store = PgvectorVectorStore(dsn=settings.postgres_dsn)
    conn = store._connect()
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'embeddings'")
        assert cur.fetchone() is not None
    store.upsert(
        ulid="01J0EMB0000000000000000Z",
        deal_id="01J0DEAL000000000000000099",
        node_ulid="01J0LI0000000000000000ZZ",
        embedding=[1.0] * 384,
        model_version="bge-small-en-v1.5",
    )
    results = store.retrieve([1.0] * 384, deal_id="01J0DEAL000000000000000099", limit=1)
    assert results and results[0]["node_ulid"] == "01J0LI0000000000000000ZZ"
    with conn.cursor() as cur:
        cur.execute("DELETE FROM embeddings WHERE ulid = '01J0EMB0000000000000000Z'")
        conn.commit()
    store.close()
