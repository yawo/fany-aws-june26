"""Raw stored object is ciphertext; download decrypts to the original bytes."""

from __future__ import annotations

from fany_ingestion import extract
from fany_ingestion.crypto import constant_time_eq

from tests.ingestion.conftest import make_text_pdf


def test_storage_holds_ciphertext_not_plaintext(registry) -> None:
    content = make_text_pdf("Top secret deal terms")
    extraction = extract(content, "secret.pdf")
    doc, _ = registry.ingest(
        filename="secret.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    stored = registry.storage.get(doc.storage_key)
    assert not constant_time_eq(stored, content)
    assert content not in stored
    assert b"Top secret deal terms" not in stored


def test_download_decrypts_to_original_bytes(registry) -> None:
    content = make_text_pdf("Confidential financials")
    extraction = extract(content, "f.pdf")
    doc, _ = registry.ingest(
        filename="f.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    decrypted = registry.decrypted_blob(doc.ulid)
    assert constant_time_eq(decrypted, content)
