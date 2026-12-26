"""DD M6: inventory metadata, lifecycle states, corrections, audit.

Acceptance covered: unknown metadata stays null; classifier kind/confidence
immutable with reviewer corrections in ``corrected_kind``; uploaded is not
reconciled; unknown classification stays review-required; metadata/lifecycle
changes are actor-attributed and audited; task failure lands in ``failed``.
"""

from __future__ import annotations

import asyncio

import pytest
from fany_config.audit_event import AuditEventType
from fany_ingestion import create_app
from fany_ingestion.classifier import Classification
from fany_ingestion.extractor import ExtractionResult, TextBlock
from fastapi.testclient import TestClient

ACTOR = {"X-Actor-Id": "analyst-1"}


def _extraction(text: str = "Annual Report 2023") -> ExtractionResult:
    return ExtractionResult(text_blocks=[TextBlock(text=text, page=1)], pages=1)


def _ingest(registry, deal_id: str, content: bytes, **kw):
    defaults = {
        "filename": "doc.pdf",
        "content": content,
        "mime": "application/pdf",
        "client_id": "client-1",
        "deal_id": deal_id,
    }
    defaults.update(kw)
    doc, _ = registry.ingest(**defaults)
    return doc


def test_unknown_metadata_stays_null_and_lifecycle_uploaded(registry, events) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"raw-bytes-1")
    assert doc.status == "uploaded"  # never the legacy "received"
    for field in (
        "entity_name",
        "perimeter",
        "reporting_period",
        "currency",
        "units",
        "language",
        "information_status",
        "version_label",
        "superseded_by_ulid",
        "corrected_kind",
        "classification_via",
    ):
        assert getattr(doc, field) is None, field

    client = TestClient(create_app(registry=registry))
    body = client.get(f"/documents/{doc.ulid}").json()
    assert body["status"] == "uploaded"
    assert body["lifecycle_status"] == "uploaded"
    assert body["effective_kind"] == "other"
    assert body["reporting_period"] is None
    assert body["currency"] is None


def test_legacy_received_status_reads_as_uploaded(registry) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"legacy")
    # Simulate a pre-M6 row.
    from fany_ingestion.models import Document
    from sqlalchemy import select

    with registry._sessionmaker() as session:
        row = session.scalar(select(Document).where(Document.ulid == doc.ulid))
        row.status = "received"
        session.commit()
    fetched = registry.get_document(doc.ulid)
    assert fetched.lifecycle_status == "uploaded"
    client = TestClient(create_app(registry=registry))
    assert client.get(f"/documents/{doc.ulid}").json()["status"] == "uploaded"
    # And it can transition from uploaded.
    moved = registry.transition(doc.ulid, "classified", actor="analyst-1")
    assert moved.status == "classified"


def test_extraction_with_unknown_or_low_confidence_is_review_required(registry) -> None:
    deal = registry.create_deal("client-1")
    unknown = _ingest(
        registry,
        deal.ulid,
        b"unknown-doc",
        classification=Classification("other", 0.0, "fallback"),
        extraction=_extraction("unclassifiable"),
    )
    assert unknown.status == "review_required"
    assert unknown.classification_via == "fallback"

    low = _ingest(
        registry,
        deal.ulid,
        b"low-conf-doc",
        classification=Classification("annual_report", 0.4, "rule"),
        extraction=_extraction(),
    )
    assert low.status == "review_required"

    known = _ingest(
        registry,
        deal.ulid,
        b"known-doc",
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=_extraction(),
    )
    assert known.status == "extracted"
    assert known.classification_via == "rule"


def test_attach_extraction_classifies_and_marks_review_required(registry) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"async-doc")
    assert doc.status == "uploaded"
    attached = registry.attach_extraction(doc.ulid, _extraction("some memo text"))
    assert attached.status == "review_required"
    assert attached.classification_via == "fallback"

    doc2 = _ingest(registry, deal.ulid, b"async-doc-2")
    attached2 = registry.attach_extraction(doc2.ulid, _extraction("Annual Report 2023"))
    assert attached2.status == "extracted"
    assert attached2.kind == "annual_report"
    assert attached2.classification_via == "rule"


def test_uploaded_is_not_reconciled_and_reconciled_is_audited(registry, events) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"recon-doc")
    with pytest.raises(ValueError, match="not allowed"):
        registry.transition(doc.ulid, "reconciled", actor="analyst-1")
    assert registry.get_document(doc.ulid).status == "uploaded"

    registry.attach_extraction(doc.ulid, _extraction("Annual Report 2023"))
    reconciled = registry.transition(doc.ulid, "reconciled", actor="analyst-1", reason="tied to TB")
    assert reconciled.status == "reconciled"
    lifecycle = [
        e for e in events.audit_events if e.event is AuditEventType.DOCUMENT_LIFECYCLE_CHANGED
    ]
    assert lifecycle[-1].actor == "analyst-1"
    assert lifecycle[-1].extra["status_from"] == "extracted"
    assert lifecycle[-1].extra["status_to"] == "reconciled"
    assert lifecycle[-1].extra["reason"] == "tied to TB"
    assert lifecycle[-1].input_ref == doc.ulid
    assert lifecycle[-1].deal_id == deal.ulid


def test_transition_requires_actor_and_known_status(registry) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"actor-doc")
    with pytest.raises(ValueError, match="actor"):
        registry.transition(doc.ulid, "classified", actor="")
    with pytest.raises(ValueError, match="unknown lifecycle"):
        registry.transition(doc.ulid, "received", actor="analyst-1")
    with pytest.raises(KeyError):
        registry.transition("01J0MISSING00000000000000", "classified", actor="analyst-1")


def test_metadata_patch_validates_and_audits(registry, events) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(
        registry,
        deal.ulid,
        b"meta-doc",
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=_extraction(),
    )
    client = TestClient(create_app(registry=registry))

    # Actor header required.
    assert (
        client.patch(f"/documents/{doc.ulid}/metadata", json={"currency": "EUR"}).status_code == 400
    )
    # Unknown document.
    resp = client.patch(
        "/documents/01J0MISSING00000000000000/metadata",
        json={"currency": "EUR"},
        headers=ACTOR,
    )
    assert resp.status_code == 404
    # Invalid values rejected.
    for payload in (
        {"currency": "EURO"},
        {"currency": "E1R"},
        {"information_status": "published"},
        {"corrected_kind": "spreadsheet"},
        {"kind": "interim"},  # classifier kind immutable / not allow-listed
        {"classification_via": "llm"},
        {"actor": "someone-else"},
        {"status": "received"},
        {"entity_name": "x" * 257},
    ):
        resp = client.patch(f"/documents/{doc.ulid}/metadata", json=payload, headers=ACTOR)
        assert resp.status_code == 400, payload

    resp = client.patch(
        f"/documents/{doc.ulid}/metadata",
        json={
            "entity_name": "ACME GmbH",
            "perimeter": "group",
            "reporting_period": "FY2023",
            "currency": "eur",
            "units": "EUR thousands",
            "language": "de",
            "information_status": "audited",
            "version_label": "v2",
        },
        headers=ACTOR,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["entity_name"] == "ACME GmbH"
    assert body["reporting_period"] == "FY2023"
    assert body["currency"] == "EUR"  # normalised
    assert body["information_status"] == "audited"

    audit = [e for e in events.audit_events if e.event is AuditEventType.DOCUMENT_METADATA_UPDATED]
    assert len(audit) == 1
    assert audit[0].actor == "analyst-1"
    assert audit[0].extra["fields"]["reporting_period"] == {"from": None, "to": "FY2023"}
    assert audit[0].input_ref == audit[0].output_ref == doc.ulid

    # Clearing a field returns it to unknown (null), audited as such.
    resp = client.patch(
        f"/documents/{doc.ulid}/metadata", json={"reporting_period": None}, headers=ACTOR
    )
    assert resp.json()["reporting_period"] is None


def test_corrected_kind_moves_checklist_and_keeps_classifier_kind(registry, events) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "interim"])
    doc = _ingest(
        registry,
        deal.ulid,
        b"misclassified",
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=_extraction(),
    )
    coverage = registry.coverage(deal.ulid)
    assert coverage["missing"] == [{"kind": "interim"}]

    updated = registry.patch_metadata(doc.ulid, {"corrected_kind": "interim"}, actor="analyst-1")
    assert updated.kind == "annual_report"  # classifier output immutable
    assert updated.classification_confidence == 0.9
    assert updated.effective_kind == "interim"

    coverage = registry.coverage(deal.ulid)
    # Old kind demoted back to missing (its row pointed at this document and
    # no other document carries it); new kind received.
    assert coverage["missing"] == [{"kind": "annual_report"}]
    analysed = coverage["analysed"][0]
    assert analysed["kind"] == "annual_report"
    assert analysed["effective_kind"] == "interim"
    assert analysed["lifecycle_status"] == "extracted"

    audit = [e for e in events.audit_events if e.event is AuditEventType.DOCUMENT_METADATA_UPDATED]
    assert audit[-1].extra["fields"]["corrected_kind"] == {"from": None, "to": "interim"}


def test_corrected_kind_does_not_demote_when_another_document_covers_old_kind(registry) -> None:
    deal = registry.create_deal("client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "interim"])
    first = _ingest(
        registry,
        deal.ulid,
        b"ar-1",
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=_extraction(),
    )
    _ingest(
        registry,
        deal.ulid,
        b"ar-2",
        classification=Classification("annual_report", 0.9, "rule"),
        extraction=_extraction(),
    )
    registry.patch_metadata(first.ulid, {"corrected_kind": "interim"}, actor="analyst-1")
    coverage = registry.coverage(deal.ulid)
    assert coverage["missing"] == []


def test_superseded_by_validation(registry) -> None:
    deal = registry.create_deal("client-1")
    other_deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"v1")
    replacement = _ingest(registry, deal.ulid, b"v2")
    foreign = _ingest(registry, other_deal.ulid, b"foreign")

    with pytest.raises(ValueError, match="itself"):
        registry.patch_metadata(doc.ulid, {"superseded_by_ulid": doc.ulid}, actor="a")
    with pytest.raises(ValueError, match="not found"):
        registry.patch_metadata(
            doc.ulid, {"superseded_by_ulid": "01J0MISSING00000000000000"}, actor="a"
        )
    with pytest.raises(ValueError, match="another deal"):
        registry.patch_metadata(doc.ulid, {"superseded_by_ulid": foreign.ulid}, actor="a")

    updated = registry.patch_metadata(doc.ulid, {"superseded_by_ulid": replacement.ulid}, actor="a")
    assert updated.is_superseded
    with pytest.raises(ValueError, match="cycle"):
        registry.patch_metadata(replacement.ulid, {"superseded_by_ulid": doc.ulid}, actor="a")


def test_patch_metadata_status_transition_audited(registry, events) -> None:
    deal = registry.create_deal("client-1")
    doc = _ingest(
        registry,
        deal.ulid,
        b"status-doc",
        classification=Classification("other", 0.0, "fallback"),
        extraction=_extraction("memo"),
    )
    assert doc.status == "review_required"
    client = TestClient(create_app(registry=registry))
    resp = client.patch(
        f"/documents/{doc.ulid}/metadata",
        json={"corrected_kind": "interim", "status": "reconciled", "reason": "reviewed"},
        headers=ACTOR,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "reconciled"
    kinds = [e.event for e in events.audit_events]
    assert AuditEventType.DOCUMENT_METADATA_UPDATED in kinds
    assert AuditEventType.DOCUMENT_LIFECYCLE_CHANGED in kinds


def test_task_failure_marks_failed(registry, events, monkeypatch) -> None:
    from fany_ingestion import app as ingestion_app
    from fany_ingestion import extractor as extractor_module
    from fany_ingestion.tasks import extract_document

    deal = registry.create_deal("client-1")
    doc = _ingest(registry, deal.ulid, b"failing-doc")

    monkeypatch.setattr(ingestion_app, "_build_registry", lambda: registry)

    def _boom(content: bytes, filename: str):
        raise RuntimeError("docling exploded")

    monkeypatch.setattr(extractor_module, "extract", _boom)
    result = asyncio.run(extract_document({}, document_ulid=doc.ulid, deal_id=deal.ulid))
    assert result.startswith("error:")
    assert registry.get_document(doc.ulid).status == "failed"
    lifecycle = [
        e for e in events.audit_events if e.event is AuditEventType.DOCUMENT_LIFECYCLE_CHANGED
    ]
    assert lifecycle[-1].actor == "ingestion-worker"
    assert lifecycle[-1].extra["status_to"] == "failed"

    # Failed documents can be re-queued via uploaded.
    registry.transition(doc.ulid, "uploaded", actor="analyst-1")
    assert registry.get_document(doc.ulid).status == "uploaded"


def test_task_idempotency_uses_extraction_key(registry, monkeypatch) -> None:
    from fany_ingestion import app as ingestion_app
    from fany_ingestion.tasks import extract_document

    deal = registry.create_deal("client-1")
    # Extraction attached but classification unknown -> review_required, and
    # the task must not re-extract it.
    doc = _ingest(
        registry,
        deal.ulid,
        b"already-done",
        classification=Classification("other", 0.0, "fallback"),
        extraction=_extraction("memo"),
    )
    assert doc.status == "review_required"
    monkeypatch.setattr(ingestion_app, "_build_registry", lambda: registry)
    result = asyncio.run(extract_document({}, document_ulid=doc.ulid, deal_id=deal.ulid))
    assert result == "already-extracted"
    assert registry.get_document(doc.ulid).status == "review_required"


def test_event_publisher_audit_stream_shape_and_best_effort() -> None:
    import json

    from fany_config.audit_event import AuditEvent
    from fany_ingestion.events import EventPublisher

    captured: dict = {}

    class _FakeRedis:
        def xadd(self, stream, body):
            captured["stream"] = stream
            captured["body"] = body
            return "1-0"

    publisher = EventPublisher.__new__(EventPublisher)
    publisher._stream = "fany.events"
    publisher._redis = _FakeRedis()  # type: ignore[attr-defined]
    event = AuditEvent(
        ts="2026-12-26T00:00:00+00:00",
        event=AuditEventType.DOCUMENT_METADATA_UPDATED,
        actor="analyst-1",
        deal_id="deal-1",
        input_ref="doc-1",
        output_ref="doc-1",
        extra={"fields": {"currency": {"from": None, "to": "EUR"}}},
    )
    assert publisher.publish_audit(event) == "1-0"
    assert captured["stream"] == "fany:audit"
    payload = json.loads(captured["body"]["event"])
    assert payload["event"] == "document.metadata_updated"
    assert payload["actor"] == "analyst-1"

    class _BrokenRedis:
        def xadd(self, stream, body):
            raise ConnectionError("redis down")

    publisher._redis = _BrokenRedis()  # type: ignore[attr-defined]
    assert publisher.publish_audit(event) is None  # best-effort, no raise
