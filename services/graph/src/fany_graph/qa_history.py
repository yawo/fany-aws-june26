"""Deal Q&A history store (AGENTS_21, Fable review P0 #1).

Every Q&A exchange is appended to the deal's audit-visible history. In-memory by
default (hermetic tests + dev); a postgres backend persists the transcript so a
restart does not wipe the deal's conversation. The per-exchange *audit* envelope
already reaches the audit service via the ``deal.qa`` sink (P0 #3) — this store
is the queryable ``GET /deals/{id}/qa/history`` transcript.
"""

from __future__ import annotations

import threading
from typing import Protocol

from fany_graph.qa import QAAnswer


class QaHistoryStore(Protocol):
    def add(self, deal_id: str, answer: QAAnswer) -> None: ...

    def list(self, deal_id: str) -> list[QAAnswer]: ...


class InMemoryQaHistoryStore:
    """Process-local Q&A history (thread-safe)."""

    def __init__(self) -> None:
        self._by_deal: dict[str, list[QAAnswer]] = {}
        self._lock = threading.RLock()

    def add(self, deal_id: str, answer: QAAnswer) -> None:
        with self._lock:
            self._by_deal.setdefault(deal_id, []).append(answer)

    def list(self, deal_id: str) -> list[QAAnswer]:
        with self._lock:
            return list(self._by_deal.get(deal_id, []))


class PostgresQaHistoryStore(InMemoryQaHistoryStore):
    """Production Q&A history backed by postgres (Fable review P0 #1).

    Each exchange is appended to ``qa_history`` (schema in
    ``infra/init/embeddings_schema.sql``, the graph service's postgres) as a
    JSONB ``QAAnswer`` payload; the listing re-reads it so a restart re-hydrates
    the transcript. Constructed lazily from the DSN so the service boots without
    a live postgres.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        super().__init__()
        self._dsn = dsn
        self._conn: object | None = None

    def _connect(self) -> object:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        conn.autocommit = True
        self._conn = conn
        return self._conn

    def add(self, deal_id: str, answer: QAAnswer) -> None:  # pragma: no cover
        import json

        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "INSERT INTO qa_history (deal_id, payload) VALUES (%s, %s)",
                (deal_id, json.dumps(answer.model_dump(mode="json"), sort_keys=True)),
            )
            conn.commit()  # type: ignore[attr-defined]

    def list(self, deal_id: str) -> list[QAAnswer]:  # pragma: no cover - integration only
        import json

        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT payload FROM qa_history WHERE deal_id = %s ORDER BY id",
                (deal_id,),
            )
            rows = cur.fetchall()
        return [
            QAAnswer.model_validate(json.loads(r[0]) if isinstance(r[0], str) else r[0])
            for r in rows
        ]


def get_qa_history_store(dsn: str | None = None) -> QaHistoryStore:
    """Return a Q&A history store: postgres when a DSN is set, else in-memory."""
    if dsn:
        return PostgresQaHistoryStore(dsn)
    return InMemoryQaHistoryStore()


__all__ = [
    "InMemoryQaHistoryStore",
    "PostgresQaHistoryStore",
    "QaHistoryStore",
    "get_qa_history_store",
]
