"""test_event_schema: every emitted event validates against AuditEvent (AGENTS_08)."""

from __future__ import annotations

from datetime import UTC, datetime

from fany_config import AUDIT_SCHEMA_VERSION, AuditEvent, AuditEventType


def _now() -> str:
    return datetime.now(UTC).isoformat()


def test_minimal_event_validates() -> None:
    e = AuditEvent(ts=_now(), event=AuditEventType.RULE_FIRED, actor="fany-rules")
    row = e.to_audit_row()
    assert row["schema_version"] == AUDIT_SCHEMA_VERSION
    assert row["event"] == "rule.fired"
    assert row["actor"] == "fany-rules"
    # Versioning fields are present (even when None) per the AGENTS_08 note.
    for key in ("schema_version", "rules_version", "extractor_version", "agent_version"):
        assert key in row


def test_full_event_validates_and_round_trips() -> None:
    e = AuditEvent(
        ts=_now(),
        event=AuditEventType.ENTITY_EXTRACTED,
        actor="fany-graph",
        deal_id="01J0DEAL000000000000000001",
        rules_version="1.0.0",
        extractor_version="fany-extract-0.2",
        agent_version="fany-agents-0.1",
        input_ref="01J0LI0000000000000000AA",
        output_ref="01J0LI0000000000000000AA",
        source_refs=["01J0DOC000000000000000001", "01J0LI0000000000000000AA"],
        confidence=0.92,
        extra={"canonical_ifrs": "OperatingExpense", "page": 4},
    )
    row = e.to_audit_row()
    again = AuditEvent.model_validate(row)
    assert again == e


def test_every_event_type_is_emittable() -> None:
    # Every member of the closed vocabulary must round-trip through the schema.
    for kind in AuditEventType:
        e = AuditEvent(ts=_now(), event=kind, actor="test")
        again = AuditEvent.model_validate(e.to_audit_row())
        assert again.event is kind


def test_confidence_bounds_enforced() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        AuditEvent(ts=_now(), event=AuditEventType.RULE_FIRED, actor="x", confidence=1.5)
