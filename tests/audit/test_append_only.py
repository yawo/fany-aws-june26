"""test_append_only: duplicate ulid insert rejected (AGENTS_08)."""

from __future__ import annotations

import pytest
from fany_audit.store import DuplicateAuditEventError
from fany_config import AuditEvent, AuditEventType


def _event(ulid: str) -> AuditEvent:
    return AuditEvent(
        ulid=ulid,  # type: ignore[call-arg]
        ts="2026-06-27T00:00:00+00:00",
        event=AuditEventType.RULE_FIRED,
        actor="fany-rules",
        rules_version="1.0.0",
    )


def test_duplicate_ulid_rejected_by_store(store) -> None:
    store.append(_event("01J0TEST0000000000000000AA"))
    with pytest.raises(DuplicateAuditEventError, match="append-only"):
        store.append(_event("01J0TEST0000000000000000AA"))


def test_http_endpoint_returns_409_on_duplicate(client) -> None:
    body = {"event": _event("01J0TEST0000000000000000AB").model_dump(mode="json")}
    r = client.post("/audit/events", json=body)
    assert r.status_code == 201
    r2 = client.post("/audit/events", json=body)
    assert r2.status_code == 409
    assert "append-only" in r2.json()["detail"]


def test_corrections_are_new_rows_referencing_prior(store) -> None:
    """Append-only: corrections are new rows that cite the prior via extra.corrects."""
    original = _event("01J0TEST0000000000000000AC")
    store.append(original)
    correction = AuditEvent(
        ulid="01J0TEST0000000000000000AD",  # type: ignore[call-arg]
        ts="2026-06-27T00:00:01+00:00",
        event=AuditEventType.RULE_FIRED,
        actor="fany-rules",
        rules_version="1.0.0",
        extra={"corrects": original.ulid, "note": "confidence revised down"},
    )
    store.append(correction)
    assert store.count() == 2
    assert store.get(correction.ulid).extra["corrects"] == original.ulid
