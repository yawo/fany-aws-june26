"""PostgresVersionStore mirrors VersionStore (Fable review P0 #1).

The append-only analysis-version log must survive a restart. The factory tests
are hermetic (no DSN -> in-memory); the restart test is gated by
``REQUIRES_INFRA=1`` (needs the postgres container mounting
``infra/init/agents_schema.sql``).
"""

from __future__ import annotations

import os

import pytest
from fany_agents.versions import PostgresVersionStore, VersionStore, get_version_store


def test_get_version_store_defaults_to_in_memory_without_dsn() -> None:
    store = get_version_store(dsn=None)
    assert isinstance(store, VersionStore)
    assert not isinstance(store, PostgresVersionStore)


def test_get_version_store_uses_postgres_when_dsn_set() -> None:
    store = get_version_store(dsn="postgresql://fany:pw@localhost:5432/fany")
    assert isinstance(store, PostgresVersionStore)


def test_in_memory_version_log_is_append_only_and_parented() -> None:
    store = VersionStore()
    v1 = store.record(
        "d1", run_id="01J0RUN0000000000000000A1", document_set_hash="h1", adjusted_financials=None
    )
    v2 = store.record(
        "d1", run_id="01J0RUN0000000000000000A2", document_set_hash="h2", adjusted_financials=None
    )
    assert (v1.version, v1.parent_version) == (1, None)
    assert (v2.version, v2.parent_version) == (2, 1)
    assert [v.version for v in store.list("d1")] == [1, 2]
    assert store.latest("d1").version == 2


@pytest.fixture
def store() -> PostgresVersionStore:
    from fany_config import get_settings

    st = PostgresVersionStore(dsn=get_settings().postgres_dsn)
    conn = st._connect()
    with conn.cursor() as cur:
        cur.execute("TRUNCATE analysis_versions")
        conn.commit()
    return st


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_versions_survive_restart(store: PostgresVersionStore) -> None:
    store.record(
        "d1",
        run_id="01J0RUN0000000000000000A1",
        document_set_hash="h1",
        adjusted_financials={"ebitda": 1.0},
    )
    store.record(
        "d1",
        run_id="01J0RUN0000000000000000A2",
        document_set_hash="h2",
        adjusted_financials={"ebitda": 2.0},
    )
    from fany_config import get_settings

    restarted = PostgresVersionStore(dsn=get_settings().postgres_dsn)
    versions = restarted.list("d1")
    assert [v.version for v in versions] == [1, 2]
    assert versions[1].parent_version == 1
    assert restarted.latest("d1").version == 2
