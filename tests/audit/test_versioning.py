"""test_versioning: event carries all four version fields (AGENTS_08)."""

from __future__ import annotations

from fany_config import AUDIT_SCHEMA_VERSION, AuditEvent, AuditEventType

REQUIRED_VERSION_FIELDS = (
    "schema_version",
    "rules_version",
    "extractor_version",
    "agent_version",
)


def test_event_carries_all_four_version_fields() -> None:
    e = AuditEvent(
        ts="2026-06-27T00:00:00+00:00",
        event=AuditEventType.RULE_FIRED,
        actor="fany-rules",
        rules_version="1.0.0",
        extractor_version="fany-extract-0.2",
        agent_version="fany-agents-0.1",
    )
    row = e.to_audit_row()
    for field in REQUIRED_VERSION_FIELDS:
        assert field in row, f"missing version field {field}"
    assert row["schema_version"] == AUDIT_SCHEMA_VERSION


def test_persisted_row_preserves_version_fields(store) -> None:
    e = AuditEvent(
        ts="2026-06-27T00:00:00+00:00",
        event=AuditEventType.ENTITY_EXTRACTED,
        actor="fany-graph",
        deal_id="01J0DEAL000000000000000001",
        rules_version="1.0.0",
        extractor_version="fany-extract-0.2",
        agent_version="fany-agents-0.1",
    )
    store.append(e)
    persisted = store.get(e.ulid)
    assert persisted is not None
    for field in REQUIRED_VERSION_FIELDS:
        assert hasattr(persisted, field)
    assert persisted.rules_version == "1.0.0"
    assert persisted.extractor_version == "fany-extract-0.2"
    assert persisted.agent_version == "fany-agents-0.1"


def test_cross_layer_events_each_carry_versions(store) -> None:
    """One event per producer layer; each carries its own version stamps."""
    layers = [
        AuditEvent(
            ts="2026-06-27T00:00:00+00:00",
            event=AuditEventType.DOCUMENT_INGESTED,
            actor="fany-ingestion",
            extractor_version="fany-ingest-0.1",
        ),
        AuditEvent(
            ts="2026-06-27T00:00:01+00:00",
            event=AuditEventType.IFRS_NORMALISED,
            actor="fany-graph",
            extractor_version="fany-extract-0.2",
        ),
        AuditEvent(
            ts="2026-06-27T00:00:02+00:00",
            event=AuditEventType.RULE_FIRED,
            actor="fany-rules",
            rules_version="1.0.0",
        ),
        AuditEvent(
            ts="2026-06-27T00:00:03+00:00",
            event=AuditEventType.AGENT_DISPATCHED,
            actor="fany-agents",
            agent_version="fany-agents-0.1",
            rules_version="1.0.0",
        ),
        AuditEvent(
            ts="2026-06-27T00:00:04+00:00",
            event=AuditEventType.MODEL_ASSUMPTION,
            actor="fany-models",
            rules_version="1.0.0",
        ),
    ]
    for e in layers:
        store.append(e)
    assert store.count() == len(layers)
    for e in layers:
        row = store.get(e.ulid).to_audit_row()
        assert row["schema_version"] == AUDIT_SCHEMA_VERSION
        for field in REQUIRED_VERSION_FIELDS:
            assert field in row
