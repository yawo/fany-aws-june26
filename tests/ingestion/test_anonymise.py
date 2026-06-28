"""Anonymise endpoint behaviour with Presidio disabled (mock fixture)."""

from __future__ import annotations

import pytest
from fany_ingestion import create_app, extract
from fastapi.testclient import TestClient

from tests.ingestion.conftest import make_text_pdf


def _client(registry) -> TestClient:
    app = create_app(registry=registry)
    return TestClient(app)


def test_anonymise_skipped_header_when_presidio_disabled(
    registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fany_config import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    monkeypatch.setenv("PRESIDIO_ENABLED", "false")
    content = make_text_pdf("Contact ceo@acme.example IBAN DE89370400440532013000")
    extraction = extract(content, "pii.pdf")
    doc, _ = registry.ingest(
        filename="pii.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    client = _client(registry)
    r = client.post(f"/documents/{doc.ulid}/anonymise")
    assert r.status_code == 200
    assert r.headers.get("X-Presidio-Skipped") == "true"
    body = r.json()
    assert "ceo@acme.example" not in body["anonymised"]
    assert "DE89370400440532013000" not in body["anonymised"]
    assert any(f["entity_type"] == "EMAIL_ADDRESS" for f in body["findings"])


def test_anonymise_returns_404_for_unknown_document(registry) -> None:
    client = _client(registry)
    r = client.post("/documents/01AAAAAAAAAAAAAAAAAAAAAAAAAA/anonymise")
    assert r.status_code == 404
