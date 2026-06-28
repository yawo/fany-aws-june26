"""Docling/pypdf JSON has text_blocks and tables; page references present."""

from __future__ import annotations

from fany_ingestion import extract

from tests.ingestion.conftest import make_text_pdf


def test_extraction_has_text_blocks_and_page_refs() -> None:
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    result = extract(content, "annual_report.pdf")
    payload = result.to_dict()
    assert isinstance(payload["text_blocks"], list)
    assert len(payload["text_blocks"]) >= 1
    block = payload["text_blocks"][0]
    assert "page" in block and block["page"] >= 1
    assert "text" in block
    assert "tables" in payload
    assert payload["pages"] >= 1


def test_extraction_payload_round_trips_via_registry(registry) -> None:
    content = make_text_pdf("Interim half-year report H1 2023")
    extraction = extract(content, "interim.pdf")
    doc, _ = registry.ingest(
        filename="interim.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    payload = registry.extraction_payload(doc.ulid)
    assert payload["pages"] >= 1
    assert any("Interim" in b["text"] for b in payload["text_blocks"])
