"""PostgresBenchmarkStore mirrors the in-memory store (Fable review P0 #1).

The benchmark corpus (the moat) must accumulate across restarts + replicas.
Factory tests are hermetic (no DSN -> in-memory); the restart test is gated by
``REQUIRES_INFRA=1`` (needs the postgres container mounting
``infra/init/rules_schema.sql``).
"""

from __future__ import annotations

import os

import pytest
from fany_config import BenchmarkKey, BenchmarkSource
from fany_rules.benchmarks import (
    InMemoryBenchmarkStore,
    PostgresBenchmarkStore,
    get_benchmark_store,
)

KEY = BenchmarkKey(adjustment_type="cfi.lease", sector="fintech", size_band="mid")


def test_get_benchmark_store_defaults_to_in_memory_without_dsn() -> None:
    store = get_benchmark_store(dsn=None)
    assert isinstance(store, InMemoryBenchmarkStore)
    assert not isinstance(store, PostgresBenchmarkStore)


def test_get_benchmark_store_uses_postgres_when_dsn_set() -> None:
    store = get_benchmark_store(dsn="postgresql://fany:pw@localhost:5432/fany")
    assert isinstance(store, PostgresBenchmarkStore)


def test_in_memory_records_values_and_source_mix() -> None:
    store = InMemoryBenchmarkStore()
    for v in (1.0, 2.0, 3.0):
        store.record(KEY, v, BenchmarkSource.ENGAGEMENT)
    assert sorted(store.values(KEY)) == [1.0, 2.0, 3.0]
    dist = store.get(KEY)
    assert dist.n == 3


@pytest.fixture
def store() -> PostgresBenchmarkStore:
    from fany_config import get_settings

    st = PostgresBenchmarkStore(dsn=get_settings().postgres_dsn)
    conn = st._connect()
    with conn.cursor() as cur:  # type: ignore[attr-defined]
        cur.execute("TRUNCATE benchmark_observations")
        conn.commit()  # type: ignore[attr-defined]
    return st


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_corpus_survives_restart(store: PostgresBenchmarkStore) -> None:
    for v in (10.0, 20.0, 30.0, 40.0, 50.0):
        store.record(KEY, v, BenchmarkSource.ENGAGEMENT)
    from fany_config import get_settings

    restarted = PostgresBenchmarkStore(dsn=get_settings().postgres_dsn)
    assert sorted(restarted.values(KEY)) == [10.0, 20.0, 30.0, 40.0, 50.0]
    assert restarted.get(KEY).n == 5
