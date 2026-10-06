"""Benchmark store (AGENTS_25).

Accumulates adjustment-intensity observations per ``(adjustment_type, sector,
size_band)`` bucket and serves distribution stats. Written on every completed
analysis version; anonymisation is structural — :class:`BenchmarkKey` has no
company field, so a name cannot be recorded and therefore cannot leak.

# ponytail: in-memory lists per bucket; move to a Postgres table with a
# percentile aggregate when the corpus outgrows memory.
"""

from __future__ import annotations

from typing import Any, Protocol

from fany_config import (
    BenchmarkDistribution,
    BenchmarkKey,
    BenchmarkSource,
    distribution,
)


class BenchmarkStore(Protocol):
    def record(self, key: BenchmarkKey, value: float, source: BenchmarkSource) -> None: ...

    def get(self, key: BenchmarkKey) -> BenchmarkDistribution: ...

    def values(self, key: BenchmarkKey) -> list[float]: ...

    def corpus_summary(self) -> dict[str, Any]: ...


class InMemoryBenchmarkStore:
    """Hermetic in-memory implementation of :class:`BenchmarkStore`."""

    def __init__(self) -> None:
        self._obs: dict[tuple[str, str, str], list[float]] = {}
        self._src: dict[tuple[str, str, str], dict[str, int]] = {}

    def record(self, key: BenchmarkKey, value: float, source: BenchmarkSource) -> None:
        k = key.as_tuple()
        self._obs.setdefault(k, []).append(value)
        mix = self._src.setdefault(k, {})
        mix[source.value] = mix.get(source.value, 0) + 1

    def values(self, key: BenchmarkKey) -> list[float]:
        return list(self._obs.get(key.as_tuple(), []))

    def get(self, key: BenchmarkKey) -> BenchmarkDistribution:
        k = key.as_tuple()
        return distribution(key, self._obs.get(k, []), dict(self._src.get(k, {})))

    def corpus_summary(self) -> dict[str, Any]:
        by_source: dict[str, int] = {}
        for mix in self._src.values():
            for src, n in mix.items():
                by_source[src] = by_source.get(src, 0) + n
        total = sum(len(v) for v in self._obs.values())
        return {"total_observations": total, "buckets": len(self._obs), "by_source": by_source}


class PostgresBenchmarkStore:
    """Production benchmark store backed by postgres (Fable review P0 #1).

    Each :meth:`record` inserts one anonymous observation into
    ``benchmark_observations`` (schema in ``infra/init/rules_schema.sql``) so the
    corpus survives a restart and accumulates across replicas — the moat is
    durable, not per-process. Reads select the bucket's values + source mix.
    Constructed lazily from the DSN so the service boots without a live postgres.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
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

    def record(
        self, key: BenchmarkKey, value: float, source: BenchmarkSource
    ) -> None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "INSERT INTO benchmark_observations "
                "(adjustment_type, sector, size_band, value, source) "
                "VALUES (%s, %s, %s, %s, %s)",
                (key.adjustment_type, key.sector, key.size_band, value, source.value),
            )
            conn.commit()  # type: ignore[attr-defined]

    def values(self, key: BenchmarkKey) -> list[float]:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT value FROM benchmark_observations "
                "WHERE adjustment_type = %s AND sector = %s AND size_band = %s",
                (key.adjustment_type, key.sector, key.size_band),
            )
            rows = cur.fetchall()
        return [float(r[0]) for r in rows]

    def get(self, key: BenchmarkKey) -> BenchmarkDistribution:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT value, source FROM benchmark_observations "
                "WHERE adjustment_type = %s AND sector = %s AND size_band = %s",
                (key.adjustment_type, key.sector, key.size_band),
            )
            rows = cur.fetchall()
        vals = [float(r[0]) for r in rows]
        mix: dict[str, int] = {}
        for _v, src in rows:
            mix[str(src)] = mix.get(str(src), 0) + 1
        return distribution(key, vals, mix)

    def corpus_summary(self) -> dict[str, Any]:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute("SELECT source, COUNT(*) FROM benchmark_observations GROUP BY source")
            by_source = {str(s): int(n) for s, n in cur.fetchall()}
            cur.execute(
                "SELECT COUNT(DISTINCT (adjustment_type, sector, size_band)) "
                "FROM benchmark_observations"
            )
            buckets = int(cur.fetchone()[0])
        return {
            "total_observations": sum(by_source.values()),
            "buckets": buckets,
            "by_source": by_source,
        }


def get_benchmark_store(dsn: str | None = None) -> BenchmarkStore:
    """Return a benchmark store: postgres when a DSN is set, else in-memory."""
    if dsn:
        return PostgresBenchmarkStore(dsn)
    return InMemoryBenchmarkStore()


__all__ = [
    "BenchmarkStore",
    "InMemoryBenchmarkStore",
    "PostgresBenchmarkStore",
    "get_benchmark_store",
]
