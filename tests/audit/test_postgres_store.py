"""Integration: PostgresAuditStore mirrors InMemoryAuditStore (AGENTS_08).

Gated by ``REQUIRES_INFRA=1`` because it needs the live postgres container
(which mounts ``infra/init/audit_schema.sql`` via the compose init volume).
Mirrors the rules service's infra-gated pattern (``tests/rules/test_postgres_store.py``):
asserts the schema is present, the full append-only CRUD surface works, and
duplicate-ULID writes are rejected by the PRIMARY KEY.
"""

from __future__ import annotations

import os

import pytest
from fany_audit.store import PostgresAuditStore
from fany_config import AuditEvent, AuditEventType, get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def store() -> PostgresAuditStore:
    settings = get_settings()
    store = PostgresAuditStore(dsn=settings.postgres_dsn)
    # Start each test from a clean slate so the append-only table is
    # deterministic; the schema is append-only by ULID, not by row, so we
    # truncate before each test (this is a test-only convenience).
    conn = store._connect()
    with conn.cursor() as cur:
        cur.execute("TRUNCATE audit_feedback, audit_events")
        conn.commit()
    return store


def _event(
    ulid: str,
    *,
    event: AuditEventType = AuditEventType.ENTITY_EXTRACTED,
    deal_id: str = "01J0DEALAUDIT000000000001",
    actor: str = "fany-graph",
) -> AuditEvent:
    return AuditEvent(
        ulid=ulid,
        ts="2026-06-28T00:00:00+00:00",
        event=event,
        actor=actor,
        deal_id=deal_id,
        schema_version="1.0.0",
        rules_version="1.0.0",
        extractor_version="fany-extract-0.2",
        agent_version="fany-agents-0.1",
        input_ref="01J0INPUT000000000000000001",
        output_ref="01J0OUTPUT00000000000000001",
        source_refs=["01J0SRC000000000000000001"],
        confidence=0.85,
        extra={"rule_id": "cfi.revenue.related_party_concentration"},
    )


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_audit_schema_is_present(store: PostgresAuditStore) -> None:
    """The compose init volume mounted audit_schema.sql; tables exist."""
    conn = store._connect()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name IN ('audit_events','audit_feedback') "
            "ORDER BY table_name"
        )
        names = [r[0] for r in cur.fetchall()]
    assert names == ["audit_events", "audit_feedback"]


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_append_and_get_round_trip(store: PostgresAuditStore) -> None:
    event = _event("01J0EVT000000000000000001A")
    store.append(event)
    fetched = store.get(event.ulid)
    assert fetched is not None
    assert fetched.ulid == event.ulid
    assert fetched.event == AuditEventType.ENTITY_EXTRACTED
    assert fetched.deal_id == "01J0DEALAUDIT000000000001"
    assert fetched.schema_version == "1.0.0"
    assert fetched.source_refs == ["01J0SRC000000000000000001"]


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_append_only_rejects_duplicate_ulid(store: PostgresAuditStore) -> None:
    from fany_audit.store import DuplicateAuditEventError

    event = _event("01J0EVT000000000000000002A")
    store.append(event)
    with pytest.raises(DuplicateAuditEventError):
        store.append(event)


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_list_events_filters_by_deal(store: PostgresAuditStore) -> None:
    store.append(_event("01J0EVT000000000000000003A", deal_id="01J0DEALAUDIT00000000000A"))
    store.append(_event("01J0EVT000000000000000003B", deal_id="01J0DEALAUDIT00000000000B"))
    rows = store.list_events(deal_id="01J0DEALAUDIT00000000000A", limit=100)
    assert len(rows) == 1
    assert rows[0].deal_id == "01J0DEALAUDIT00000000000A"


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_events_for_entity_resolves_via_source_refs(store: PostgresAuditStore) -> None:
    store.append(_event("01J0EVT000000000000000004A"))
    rows = store.events_for_entity("01J0SRC000000000000000001")
    assert rows
    assert rows[0].ulid == "01J0EVT000000000000000004A"


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_count_by_deal(store: PostgresAuditStore) -> None:
    store.append(_event("01J0EVT000000000000000005A", deal_id="01J0DEALAUDIT00000000000C"))
    store.append(_event("01J0EVT000000000000000005B", deal_id="01J0DEALAUDIT00000000000C"))
    assert store.count(deal_id="01J0DEALAUDIT00000000000C") == 2
