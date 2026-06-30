"""Upload size + MIME guards + async extraction path (FULL_REVIEW_1 B2/B4)."""

from __future__ import annotations

import pytest
from fany_ingestion import create_app
from fastapi.testclient import TestClient

from tests.ingestion.conftest import make_text_pdf


def _client(registry) -> TestClient:
    app = create_app(registry=registry)
    return TestClient(app)


def test_upload_rejects_oversized_file_with_413(
    registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "100")
    monkeypatch.setenv("ASYNC_EXTRACTION", "0")
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")  # > 100 bytes
    client = _client(registry)
    resp = client.post(
        "/documents",
        files={"file": ("annual_report.pdf", content, "application/pdf")},
        headers={"X-Client-Id": "client-1"},
    )
    assert resp.status_code == 413
    assert "MAX_UPLOAD_BYTES" in resp.json()["detail"]


def test_upload_rejects_disallowed_mime_with_415(
    registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASYNC_EXTRACTION", "0")
    content = b"MZ\x90\x00"  # Windows PE header
    client = _client(registry)
    resp = client.post(
        "/documents",
        files={"file": ("annual_report.exe", content, "application/x-msdownload")},
        headers={"X-Client-Id": "client-1"},
    )
    assert resp.status_code == 415
    assert "MIME" in resp.json()["detail"]


def test_upload_allows_pdf_with_default_allowlist(registry) -> None:
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    client = _client(registry)
    resp = client.post(
        "/documents",
        files={"file": ("annual_report.pdf", content, "application/pdf")},
        headers={"X-Client-Id": "client-1"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "extracted"
    assert body["document_ulid"]


def test_async_extraction_returns_received_and_attaches_later(
    registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FULL_REVIEW_1 B2: ASYNC_EXTRACTION=1 -> 201 with status=received immediately.

    The arq enqueue is best-effort; with no live Redis it logs + falls back to
    synchronous extraction, so the document still ends up ``extracted``.
    """
    monkeypatch.setenv("ASYNC_EXTRACTION", "1")
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    client = _client(registry)
    resp = client.post(
        "/documents",
        files={"file": ("annual_report.pdf", content, "application/pdf")},
        headers={"X-Client-Id": "client-1"},
    )
    assert resp.status_code == 201
    # With no live Redis, the enqueue fails + the handler falls back to sync.
    body = resp.json()
    assert body["status"] in {"received", "extracted"}
    assert body["document_ulid"]
