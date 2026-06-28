"""Re-uploading the same file within a deal returns the same ulid."""

from __future__ import annotations

from fany_ingestion import extract

from tests.ingestion.conftest import make_text_pdf


def test_same_file_twice_returns_same_ulid(registry) -> None:
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    extraction = extract(content, "annual_report.pdf")
    doc1, created1 = registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    doc2, created2 = registry.ingest(
        filename="renamed.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        deal_id=doc1.deal_id,
        extraction=extraction,
    )
    assert created1 is True
    assert created2 is False
    assert doc1.ulid == doc2.ulid
    assert doc1.sha256 == doc2.sha256
    # Storage has exactly one original blob for this document (extraction
    # blob is separate). Idempotent re-upload must not create a second original.
    assert registry.storage.exists(doc1.storage_key)
    original_keys = [
        k
        for k in registry.storage._store  # noqa: SLF001
        if k.endswith(".enc") and ".extraction." not in k
    ]
    assert len(original_keys) == 1
