"""Mistral OCR backup: hermetic, mocked httpx transport, no network."""

from __future__ import annotations

import httpx
import pytest
from fany_ingestion import extractor
from fany_ingestion.extractor import MistralOcrError, TextBlock, extract

OK_PAYLOAD = {
    "model": "mistral-ocr-latest",
    "pages": [
        {
            "index": 0,
            "markdown": "# Annual Report\nRevenue 1,000",
            "tables": [
                {"format": "markdown", "content": "| Item | 2024 |\n|---|---|\n| Revenue | 1000 |"}
            ],
        },
        {"index": 1, "markdown": "Page two text with enough content to classify."},
    ],
    "usage_info": {"pages_processed": 2, "doc_size_bytes": 1234},
}


def _transport(handler):
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MISTRAL_API_KEY", "test-key-not-real")
    monkeypatch.delenv("FANY_OCR_MISTRAL_FALLBACK", raising=False)
    monkeypatch.setattr(extractor, "_has_docling", lambda: True)


def _mock_mistral(monkeypatch, handler):
    real = extractor.extract_with_mistral_ocr
    monkeypatch.setattr(
        extractor,
        "extract_with_mistral_ocr",
        lambda c, f: real(c, f, transport=_transport(handler), sleep=lambda _: None),
    )


def test_fallback_on_docling_exception(monkeypatch):
    def boom(content, filename):
        raise RuntimeError("docling exploded")

    monkeypatch.setattr(extractor, "extract_with_docling", boom)
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=OK_PAYLOAD)

    _mock_mistral(monkeypatch, handler)
    result = extract(b"%PDF-fake", "report.pdf")
    assert result.via.startswith("mistral_ocr_fallback/")
    assert result.pages == 2
    assert result.text_blocks[0].page == 1
    assert result.text_blocks[1].page == 2
    assert result.tables[0].rows == [["Item", "2024"], ["Revenue", "1000"]]
    assert seen["url"] == "https://api.mistral.ai/v1/ocr"
    assert seen["auth"] == "Bearer test-key-not-real"


def test_no_mistral_call_when_docling_succeeds(monkeypatch):
    monkeypatch.setattr(
        extractor,
        "extract_with_docling",
        lambda c, f: ([TextBlock(text="x" * 200, page=1)], [], 1),
    )
    monkeypatch.setattr(
        extractor,
        "extract_with_mistral_ocr",
        lambda c, f: pytest.fail("mistral must not be called"),
    )
    result = extract(b"%PDF-fake", "report.pdf")
    assert result.via.startswith("docling/")


def test_no_key_no_call_and_pypdf_path_kept(monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY")
    monkeypatch.setattr(extractor, "_has_docling", lambda: False)
    monkeypatch.setattr(
        extractor,
        "extract_with_mistral_ocr",
        lambda c, f: pytest.fail("mistral must not be called without key"),
    )
    from tests.ingestion.conftest import make_text_pdf

    result = extract(make_text_pdf("Annual Report 2023 of ACME GmbH"), "r.pdf")
    assert result.text_blocks
    assert "mistral" not in result.via


def test_disabled_flag_no_call(monkeypatch):
    monkeypatch.setenv("FANY_OCR_MISTRAL_FALLBACK", "false")
    monkeypatch.setattr(
        extractor, "extract_with_docling", lambda c, f: (_ for _ in ()).throw(RuntimeError("x"))
    )
    monkeypatch.setattr(
        extractor,
        "extract_with_mistral_ocr",
        lambda c, f: pytest.fail("disabled fallback must not be called"),
    )
    from tests.ingestion.conftest import make_text_pdf

    result = extract(make_text_pdf("Annual Report 2023 of ACME GmbH"), "r.pdf")
    assert result.via.startswith("pypdf/")


def test_mistral_failure_reraises_original_docling_error(monkeypatch):
    def boom(content, filename):
        raise RuntimeError("original docling error")

    monkeypatch.setattr(extractor, "extract_with_docling", boom)
    _mock_mistral(monkeypatch, lambda request: httpx.Response(401, json={"error": "no"}))
    with pytest.raises(RuntimeError, match="original docling error"):
        extract(b"%PDF-fake", "report.pdf")


def test_empty_text_trigger(monkeypatch):
    monkeypatch.setattr(
        extractor, "extract_with_docling", lambda c, f: ([TextBlock(text="  ", page=1)], [], 1)
    )
    _mock_mistral(monkeypatch, lambda request: httpx.Response(200, json=OK_PAYLOAD))
    result = extract(b"%PDF-fake", "scan.pdf")
    assert result.via.startswith("mistral_ocr_fallback/")


def test_retry_once_on_429_then_success(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={})
        return httpx.Response(200, json=OK_PAYLOAD)

    blocks, _tables, pages = extractor.extract_with_mistral_ocr(
        b"%PDF-fake", "r.pdf", transport=_transport(handler), sleep=lambda _: None
    )
    assert calls["n"] == 2
    assert pages == 2 and blocks


def test_no_retry_on_400(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(400, json={})

    with pytest.raises(MistralOcrError):
        extractor.extract_with_mistral_ocr(
            b"%PDF-fake", "r.pdf", transport=_transport(handler), sleep=lambda _: None
        )
    assert calls["n"] == 1
