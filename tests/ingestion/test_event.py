"""document.ingested event is published to the publisher."""

from __future__ import annotations

from fany_ingestion import extract

from tests.ingestion.conftest import make_text_pdf


def test_ingested_event_published(registry, events) -> None:
    content = make_text_pdf("Annual Report 2023")
    extraction = extract(content, "annual_report.pdf")
    doc, _ = registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    assert events.published
    record = events.published[-1]
    assert record["event"] == "document.ingested"
    assert record["payload"]["document_ulid"] == doc.ulid
    assert record["payload"]["deal_id"] == doc.deal_id
    assert record["payload"]["kind"] == doc.kind
