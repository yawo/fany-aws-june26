"""PostgresShareStore mirrors the in-memory store (Fable review P0 #1).

Share revocation + the access log are confidentiality records that must survive
a restart and be visible across replicas. Factory tests are hermetic (no DSN ->
in-memory); the restart test is gated by ``REQUIRES_INFRA=1`` (needs the
postgres container mounting ``infra/init/output_schema.sql``).
"""

from __future__ import annotations

import os

import pytest
from fany_output.sharing import PostgresShareStore, ShareStore, get_share_store

DEAL = "01J0DEAL000000000000000001"


def test_get_share_store_defaults_to_in_memory_without_dsn() -> None:
    store = get_share_store(dsn=None)
    assert isinstance(store, ShareStore)
    assert not isinstance(store, PostgresShareStore)


def test_get_share_store_uses_postgres_when_dsn_set() -> None:
    store = get_share_store(dsn="postgresql://fany:pw@localhost:5432/fany")
    assert isinstance(store, PostgresShareStore)


def test_in_memory_revocation_and_access_log() -> None:
    store = ShareStore()
    link = store.create(DEAL, artifact="one_page", recipient_email="lp@fund.com", expires_in_days=7)
    assert store.resolve(link.token) is not None  # logs one access
    assert len(store.accesses(link.id)) == 1
    assert store.revoke(DEAL, link.id) is True
    assert store.resolve(link.token) is None  # revoked -> dead


@pytest.fixture
def store() -> PostgresShareStore:
    from fany_config import get_settings

    st = PostgresShareStore(dsn=get_settings().postgres_dsn)
    conn = st._connect()
    with conn.cursor() as cur:  # type: ignore[attr-defined]
        cur.execute("TRUNCATE share_accesses, share_links")
        conn.commit()  # type: ignore[attr-defined]
    return st


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_revocation_survives_restart(store: PostgresShareStore) -> None:
    link = store.create(DEAL, artifact="one_page", recipient_email="lp@fund.com", expires_in_days=7)
    store.resolve(link.token)  # one access
    assert store.revoke(DEAL, link.id) is True
    from fany_config import get_settings

    restarted = PostgresShareStore(dsn=get_settings().postgres_dsn)
    # The revocation is durable: a restart does NOT un-revoke the link.
    assert restarted.resolve(link.token) is None
    assert [link_.id for link_ in restarted.list_for_deal(DEAL)] == [link.id]
    assert len(restarted.accesses(link.id)) == 1
