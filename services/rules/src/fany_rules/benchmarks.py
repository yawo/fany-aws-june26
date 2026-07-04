"""Benchmark store (AGENTS_25).

Accumulates adjustment-intensity observations per ``(adjustment_type, sector,
size_band)`` bucket and serves distribution stats. Written on every completed
analysis version; anonymisation is structural — :class:`BenchmarkKey` has no
company field, so a name cannot be recorded and therefore cannot leak.

# ponytail: in-memory lists per bucket; move to a Postgres table with a
# percentile aggregate when the corpus outgrows memory.
"""

from __future__ import annotations

from typing import Protocol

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


__all__ = ["BenchmarkStore", "InMemoryBenchmarkStore"]
