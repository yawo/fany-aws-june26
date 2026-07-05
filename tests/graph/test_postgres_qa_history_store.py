"""PostgresQaHistoryStore mirrors the in-memory store (Fable review P0 #1).

The deal Q&A transcript must survive a restart. Factory tests are hermetic
(no DSN -> in-memory); the restart test is gated by ``REQUIRES_INFRA=1`` (needs
the postgres container mounting ``infra/init/embeddings_schema.sql``).
"""

from __future__ import annotations

import os

import pytest
from fany_graph.qa import QAAnswer
from fany_graph.qa_history import (
    InMemoryQaHistoryStore,
    PostgresQaHistoryStore,
    get_qa_history_store,
)


def _answer(q: str) -> QAAnswer:
    return QAAnswer(question=q, deal_id="d1", answer="a", citations=[], confidence=0.9, found=True)


def test_get_qa_history_store_defaults_to_in_memory_without_dsn() -> None:
    store = get_qa_history_store(dsn=None)
    assert isinstance(store, InMemoryQaHistoryStore)
    assert not isinstance(store, PostgresQaHistoryStore)


def test_get_qa_history_store_uses_postgres_when_dsn_set() -> None:
    store = get_qa_history_store(dsn="postgresql://fany:pw@localhost:5432/fany")
    assert isinstance(store, PostgresQaHistoryStore)


def test_in_memory_appends_and_lists_in_order() -> None:
    store = InMemoryQaHistoryStore()
    store.add("d1", _answer("q1"))
    store.add("d1", _answer("q2"))
    assert [a.question for a in store.list("d1")] == ["q1", "q2"]
    assert store.list("other") == []


@pytest.fixture
def store() -> PostgresQaHistoryStore:
    from fany_config import get_settings

    st = PostgresQaHistoryStore(dsn=get_settings().postgres_dsn)
    conn = st._connect()
    with conn.cursor() as cur:  # type: ignore[attr-defined]
        cur.execute("TRUNCATE qa_history")
        conn.commit()  # type: ignore[attr-defined]
    return st


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_history_survives_restart(store: PostgresQaHistoryStore) -> None:
    store.add("d1", _answer("q1"))
    store.add("d1", _answer("q2"))
    from fany_config import get_settings

    restarted = PostgresQaHistoryStore(dsn=get_settings().postgres_dsn)
    assert [a.question for a in restarted.list("d1")] == ["q1", "q2"]
