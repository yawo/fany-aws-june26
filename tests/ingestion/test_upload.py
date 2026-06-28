"""Upload → registry row → status transitions to extracted."""

from __future__ import annotations

from fany_ingestion import classify, extract

from tests.ingestion.conftest import make_text_pdf


def test_upload_creates_registry_row_and_transitions_to_extracted(registry) -> None:
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    classification = classify("Annual Report 2023 of ACME GmbH")
    extraction = extract(content, "annual_report.pdf")
    doc, created = registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        classification=classification,
        extraction=extraction,
    )
    assert created is True
    assert doc.ulid
    assert doc.kind == "annual_report"
    assert doc.status == "extracted"
    assert doc.extracted_at is not None

    fetched = registry.get_document(doc.ulid)
    assert fetched is not None
    assert fetched.sha256 == doc.sha256
    assert fetched.deal_id == doc.deal_id
