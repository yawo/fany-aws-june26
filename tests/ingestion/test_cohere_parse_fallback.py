"""Cohere parse backup: hermetic, mocked httpx transport, no network.

Replaces the Mistral OCR fallback tests (Mistral removed). Wire shape
is as specified for Azure AI Foundry and unverified live (probe keys
were masked, Azure 401), so parsing is tested defensively.
"""

from __future__ import annotations

import json
import os

import httpx
import pytest
from fany_ingestion import extractor
from fany_ingestion.extractor import DocParseError, TextBlock, extract

AZURE_ROOT = "https://hotepconseil.services.ai.azure.com"
OK_PAYLOAD = {
    "pages": [
        {"markdown": {"content": "# Annual Report\n| Item | 2024 |\n|---|---|\n| Revenue | 1000 |"}}
    ]
}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("FANY_DOC_PARSE_", "AZURE_OPENAI_", "MISTRAL")):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FANY_DOC_PARSE_BASE_URL", AZURE_ROOT)
    monkeypatch.setenv("FANY_DOC_PARSE_MODEL", "Cohere-parse-v5.1")
    monkeypatch.setenv("FANY_DOC_PARSE_API_KEY", "test-key-not-real")
    monkeypatch.setattr(extractor, "_has_docling", lambda: True)


def _mock_parse(monkeypatch, handler):
    real = extractor.extract_with_cohere_parse
    monkeypatch.setattr(
        extractor,
        "extract_with_cohere_parse",
        lambda c, f: real(
            c, f, transport=httpx.MockTransport(handler), sleep=lambda _: None
        ),
    )


def test_fallback_on_docling_exception_pdf_rendered(monkeypatch):
    def boom(content, filename):
        raise RuntimeError("docling exploded")

    monkeypatch.setattr(extractor, "extract_with_docling", boom)
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["api_key"] = request.headers.get("api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=OK_PAYLOAD)

    _mock_parse(monkeypatch, handler)
    from tests.ingestion.conftest import make_text_pdf

    result = extract(make_text_pdf(pages=2), "report.pdf")
    assert result.via.startswith("cohere_parse_fallback/")
    assert result.pages == 2
    assert [b.page for b in result.text_blocks] == [1, 2]
    assert result.tables[0].rows == [["Item", "2024"], ["Revenue", "1000"]]
    assert seen["url"] == f"{AZURE_ROOT}/providers/cohere/v2/parse"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["api_key"] == "test-key-not-real"
    assert seen["body"]["model"] == "Cohere-parse-v5.1"
    assert seen["body"]["output_format"] == "markdown"
    assert seen["body"]["document"]["type"] == "image_url"
    assert seen["body"]["document"]["image_url"].startswith("data:image/png;base64,")


def test_alias_env_enables_fallback_without_flag(monkeypatch):
    # Deprecated AZURE_OPENAI_DOCUMENTINTELLIGENCE_* + no
    # FANY_DOC_PARSE_FALLBACK var: enabled by default when key present.
    for name in ("FANY_DOC_PARSE_BASE_URL", "FANY_DOC_PARSE_MODEL", "FANY_DOC_PARSE_API_KEY"):
        monkeypatch.delenv(name)
    monkeypatch.setenv("AZURE_OPENAI_DOCUMENTINTELLIGENCE_ENDPOINT", AZURE_ROOT)
    monkeypatch.setenv("AZURE_OPENAI_DOCUMENTINTELLIGENCE_MODEL", "Cohere-parse-v5.1")
    monkeypatch.setenv("AZURE_OPENAI_DOCUMENTINTELLIGENCE_API_KEY", "alias-key")
    assert extractor._doc_parse_fallback_enabled() is True


def test_no_call_when_docling_succeeds(monkeypatch):
    monkeypatch.setattr(
        extractor,
        "extract_with_docling",
        lambda c, f: ([TextBlock(text="x" * 200, page=1)], [], 1),
    )
    monkeypatch.setattr(
        extractor,
        "extract_with_cohere_parse",
        lambda c, f: pytest.fail("parse must not be called"),
    )
    result = extract(b"%PDF-fake", "report.pdf")
    assert result.via.startswith("docling/")


def test_no_slot_no_call_and_pypdf_path_kept(monkeypatch):
    for name in ("FANY_DOC_PARSE_BASE_URL", "FANY_DOC_PARSE_MODEL", "FANY_DOC_PARSE_API_KEY"):
        monkeypatch.delenv(name)
    monkeypatch.setattr(extractor, "_has_docling", lambda: False)
    monkeypatch.setattr(
        extractor,
        "extract_with_cohere_parse",
        lambda c, f: pytest.fail("parse must not be called without slot"),
    )
    from tests.ingestion.conftest import make_text_pdf

    result = extract(make_text_pdf("Annual Report 2023 of ACME GmbH"), "r.pdf")
    assert result.text_blocks
    assert "cohere_parse" not in result.via


def test_disabled_flag_no_call(monkeypatch):
    monkeypatch.setenv("FANY_DOC_PARSE_FALLBACK", "false")
    monkeypatch.setattr(
        extractor, "extract_with_docling", lambda c, f: (_ for _ in ()).throw(RuntimeError("x"))
    )
    monkeypatch.setattr(
        extractor,
        "extract_with_cohere_parse",
        lambda c, f: pytest.fail("disabled fallback must not be called"),
    )
    from tests.ingestion.conftest import make_text_pdf

    result = extract(make_text_pdf("Annual Report 2023 of ACME GmbH"), "r.pdf")
    assert result.via.startswith("pypdf/")


def test_parse_failure_reraises_original_docling_error(monkeypatch):
    def boom(content, filename):
        raise RuntimeError("original docling error")

    monkeypatch.setattr(extractor, "extract_with_docling", boom)
    _mock_parse(monkeypatch, lambda request: httpx.Response(401, json={"error": "no"}))
    from tests.ingestion.conftest import make_text_pdf

    with pytest.raises(RuntimeError, match="original docling error"):
        extract(make_text_pdf(), "report.pdf")


def test_empty_text_trigger_image(monkeypatch):
    monkeypatch.setattr(
        extractor, "extract_with_docling", lambda c, f: ([TextBlock(text="  ", page=1)], [], 1)
    )
    # Plain-string markdown shape also accepted (defensive parsing).
    _mock_parse(
        monkeypatch,
        lambda request: httpx.Response(200, json={"pages": [{"markdown": "Scanned text here"}]}),
    )
    result = extract(b"\x89PNG-fake", "scan.png")
    assert result.via.startswith("cohere_parse_fallback/")
    assert result.text_blocks[0].text == "Scanned text here"


def test_retry_once_on_429_then_success(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={})
        return httpx.Response(200, json=OK_PAYLOAD)

    blocks, _tables, pages = extractor.extract_with_cohere_parse(
        b"\x89PNG-fake", "r.png", transport=httpx.MockTransport(handler), sleep=lambda _: None
    )
    assert calls["n"] == 2
    assert pages == 1 and blocks


def test_no_retry_on_400(monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(400, json={})

    with pytest.raises(DocParseError):
        extractor.extract_with_cohere_parse(
            b"\x89PNG-fake", "r.png", transport=httpx.MockTransport(handler), sleep=lambda _: None
        )
    assert calls["n"] == 1


def test_office_format_unsupported(monkeypatch):
    with pytest.raises(DocParseError, match="unsupported"):
        extractor.extract_with_cohere_parse(b"fake", "report.docx")
    assert extractor._doc_parse_supported("report.docx") is False
