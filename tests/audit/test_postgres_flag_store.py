"""PostgresFlagLifecycleStore mirrors the in-memory store (Fable review P0 #1).

Flag assignments + resolution notes must survive a restart. Factory tests are
hermetic (no DSN -> in-memory); the restart test is gated by ``REQUIRES_INFRA=1``
(needs the postgres container mounting ``infra/init/audit_schema.sql``).
"""

from __future__ import annotations

import os

import pytest
from fany_audit.flags import (
    InMemoryFlagLifecycleStore,
    PostgresFlagLifecycleStore,
    get_flag_store,
)
from fany_config import FlagStatus


def test_get_flag_store_defaults_to_in_memory_without_dsn() -> None:
    store = get_flag_store(dsn=None)
    assert isinstance(store, InMemoryFlagLifecycleStore)
    assert not isinstance(store, PostgresFlagLifecycleStore)


def test_get_flag_store_uses_postgres_when_dsn_set() -> None:
    store = get_flag_store(dsn="postgresql://fany:pw@localhost:5432/fany")
    assert isinstance(store, PostgresFlagLifecycleStore)


def test_in_memory_sticky_assignee_and_resolution_note() -> None:
    store = InMemoryFlagLifecycleStore()
    store.set_status("d1", "F1", status=FlagStatus.ASSIGNED, assignee="me")
    # Resolving without re-sending the assignee keeps it sticky.
    st = store.set_status("d1", "F1", status=FlagStatus.RESOLVED_REJECTED, resolution_note="why")
    assert st.assignee == "me"
    assert st.resolution_note == "why"
    assert st.resolved_at is not None
    assert [s.flag_id for s in store.list("d1", status=FlagStatus.RESOLVED_REJECTED)] == ["F1"]


@pytest.fixture
def store() -> PostgresFlagLifecycleStore:
    from fany_config import get_settings

    st = PostgresFlagLifecycleStore(dsn=get_settings().postgres_dsn)
    conn = st._connect()
    with conn.cursor() as cur:  # type: ignore[attr-defined]
        cur.execute("TRUNCATE flag_lifecycle")
        conn.commit()  # type: ignore[attr-defined]
    return st


@pytest.mark.integration
@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_flag_state_survives_restart(store: PostgresFlagLifecycleStore) -> None:
    store.set_status("d1", "F1", status=FlagStatus.ASSIGNED, assignee="me")
    store.set_status("d1", "F1", status=FlagStatus.RESOLVED_REJECTED, resolution_note="why")
    from fany_config import get_settings

    restarted = PostgresFlagLifecycleStore(dsn=get_settings().postgres_dsn)
    st = restarted.get("d1", "F1")
    assert st.status is FlagStatus.RESOLVED_REJECTED
    assert st.assignee == "me"
    assert st.resolution_note == "why"
