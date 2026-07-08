"""Document request list PDF (AGENTS_31)."""

from __future__ import annotations

import io

from fany_output.generators import document_request_list_pdf
from pypdf import PdfReader


def _flat(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return " ".join("\n".join(p.extract_text() or "" for p in reader.pages).split())


_ITEMS = [
    {"kind": "annual_report", "why": "Primary source.", "blocks": "EBITDA normalisation"},
    {"kind": "audit_opinion", "why": "Confirms audit.", "blocks": "Confidence weighting"},
]


def test_request_list_pdf_names_items() -> None:
    pdf = document_request_list_pdf("deal-1", _ITEMS)
    assert pdf[:4] == b"%PDF"
    text = _flat(pdf)
    assert "Document request list" in text
    assert "annual_report" in text and "EBITDA normalisation" in text


def test_request_list_pdf_french() -> None:
    text = _flat(document_request_list_pdf("deal-1", _ITEMS, language="fr"))
    assert "Liste de documents demandés" in text
