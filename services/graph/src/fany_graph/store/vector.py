"""Vector store for the cross-document linker (FULL_REVIEW_1 C1).

The PRD Layer 2 mandate is "pgvectorscale handles retrieval". The previous
implementation retrieved candidates from a per-run in-memory dict
(``embeddings: dict[ulid, list[float]]`` in ``LinkerState``), which is
O(deal_docs^2) and unretrievable across deals — so the adjustment-dataset moat
(PRD Moat 1: "After 200 deals ... proprietary training dataset") had no shared
vector store to accumulate into.

This module adds a ``VectorStore`` protocol with two backends:

- :class:`InMemoryVectorStore` — hermetic tests + dev (no live postgres).
- :class:`PgvectorVectorStore` — production (schema in
  ``infra/init/embeddings_schema.sql``; constructed lazily so the service boots
  without the container).

The linker's ``embed`` node writes to it; ``retrieve_candidates`` queries it
(filtered by ``deal_id`` for the in-deal pass; unfiltered for the cross-deal
moat path later). The live backend is gated behind ``REQUIRES_INFRA=1``.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Protocol, runtime_checkable

log = logging.getLogger("fany_graph.store.vector")


@runtime_checkable
class VectorStore(Protocol):
    """Minimal vector store contract for the linker."""

    def upsert(
        self,
        *,
        ulid: str,
        deal_id: str,
        node_ulid: str,
        embedding: list[float],
        model_version: str,
    ) -> None: ...

    def retrieve(
        self,
        query: list[float],
        *,
        deal_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]: ...

    def count(self, *, deal_id: str | None = None) -> int: ...

    def close(self) -> None: ...


class InMemoryVectorStore:
    """Process-local vector store for tests + dev (no live postgres).

    Retrieval is an O(n) cosine similarity scan — fine for the hermetic
    fixtures (a handful of nodes per deal) but not for production scale.
    Mirrors the ``PgvectorVectorStore`` contract so the linker is
    storage-agnostic.
    """

    def __init__(self) -> None:
        self._rows: list[dict[str, Any]] = []
        self._by_ulid: dict[str, int] = {}
        self._lock = threading.RLock()

    def upsert(
        self,
        *,
        ulid: str,
        deal_id: str,
        node_ulid: str,
        embedding: list[float],
        model_version: str,
    ) -> None:
        with self._lock:
            row = {
                "ulid": ulid,
                "deal_id": deal_id,
                "node_ulid": node_ulid,
                "embedding": list(embedding),
                "model_version": model_version,
            }
            if ulid in self._by_ulid:
                self._rows[self._by_ulid[ulid]] = row
            else:
                self._by_ulid[ulid] = len(self._rows)
                self._rows.append(row)

    def retrieve(
        self,
        query: list[float],
        *,
        deal_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = list(self._rows)
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            if deal_id is not None and row["deal_id"] != deal_id:
                continue
            sim = _cosine(query, row["embedding"])
            scored.append((sim, row))
        scored.sort(key=lambda t: t[0], reverse=True)
        return [
            {
                "ulid": r["ulid"],
                "deal_id": r["deal_id"],
                "node_ulid": r["node_ulid"],
                "model_version": r["model_version"],
                "similarity": s,
            }
            for s, r in scored[:limit]
        ]

    def count(self, *, deal_id: str | None = None) -> int:
        with self._lock:
            if deal_id is None:
                return len(self._rows)
            return sum(1 for r in self._rows if r["deal_id"] == deal_id)

    def close(self) -> None:
        with self._lock:
            self._rows.clear()
            self._by_ulid.clear()


class PgvectorVectorStore:
    """Production vector store backed by pgvector + pgvectorscale (FULL_REVIEW_1 C1).

    Constructed lazily from the DSN so the service boots without a live
    postgres (the linker falls back to the in-memory store in dev). The schema
    lives in ``infra/init/embeddings_schema.sql``; the cosine ANN index is
    created when the extension is present (diskann from vectorscale, ivfflat
    from pgvector as the fallback).
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def upsert(  # pragma: no cover - integration only
        self,
        *,
        ulid: str,
        deal_id: str,
        node_ulid: str,
        embedding: list[float],
        model_version: str,
    ) -> None:
        conn = self._connect()
        # pgvector accepts a string literal like '[1,2,3]'.
        vec = "[" + ",".join(str(float(v)) for v in embedding) + "]"
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO embeddings (ulid, deal_id, node_ulid, embedding, model_version)
                   VALUES (%s, %s, %s, %s::vector, %s)
                   ON CONFLICT (ulid) DO UPDATE SET
                       deal_id = EXCLUDED.deal_id,
                       node_ulid = EXCLUDED.node_ulid,
                       embedding = EXCLUDED.embedding,
                       model_version = EXCLUDED.model_version""",
                (ulid, deal_id, node_ulid, vec, model_version),
            )
            conn.commit()

    def retrieve(  # pragma: no cover - integration only
        self,
        query: list[float],
        *,
        deal_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        conn = self._connect()
        vec = "[" + ",".join(str(float(v)) for v in query) + "]"
        where = "WHERE deal_id = %s" if deal_id is not None else ""
        # Placeholder order: similarity vector, [deal_id], order-by vector, limit.
        params: list[Any] = [vec, *([deal_id] if deal_id is not None else []), vec, limit]
        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT ulid, deal_id, node_ulid, model_version,
                           1 - (embedding <=> %s::vector) AS similarity
                    FROM embeddings
                    {where}
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s""",
                params,
            )
            rows = cur.fetchall()
        return [
            {
                "ulid": r[0],
                "deal_id": r[1],
                "node_ulid": r[2],
                "model_version": r[3],
                "similarity": float(r[4]) if r[4] is not None else 0.0,
            }
            for r in rows
        ]

    def count(self, *, deal_id: str | None = None) -> int:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            if deal_id is None:
                cur.execute("SELECT COUNT(*) FROM embeddings")
            else:
                cur.execute("SELECT COUNT(*) FROM embeddings WHERE deal_id = %s", (deal_id,))
            return int(cur.fetchone()[0])

    def close(self) -> None:  # pragma: no cover - integration only
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity for the in-memory backend (matches pgvector's ``<=>``)."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0.0 or nb == 0.0:
        return 0.0
    return float(dot / (na * nb))


def build_vector_store(*, dsn: str | None = None, use_memory: bool = False) -> VectorStore:
    """Factory: pgvector in production, in-memory when not configured (hermetic)."""
    if use_memory or not dsn:
        return InMemoryVectorStore()
    return PgvectorVectorStore(dsn)


__all__ = [
    "InMemoryVectorStore",
    "PgvectorVectorStore",
    "VectorStore",
    "build_vector_store",
]
