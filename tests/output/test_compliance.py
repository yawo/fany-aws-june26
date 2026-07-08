"""Compliance productization: disclosure annex + vendor security pack (AGENTS_30).

Gate: the annex names the real models and rule versions from the run's audit
trail; the security pack's retention figure comes from config, not a Word doc.
"""

from __future__ import annotations

import io
import json

from fany_output.compliance import DisclosureAnnex, vendor_security_pack
from fany_output.generators import disclosure_annex_pdf
from pypdf import PdfReader


def _flat(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return " ".join("\n".join(p.extract_text() or "" for p in reader.pages).split())


def test_disclosure_annex_names_models_and_rule_versions() -> None:
    annex = DisclosureAnnex(
        deal_id="wirecard",
        models_by_category={"judgment": "gpt-judge-1", "fast_extract": "gpt-fast-2"},
        rule_versions=["cfi-1.4.0", "cfi.expense.add_back.one_off-1.2.1"],
    )
    pdf = disclosure_annex_pdf(annex)
    assert pdf[:4] == b"%PDF"
    text = _flat(pdf)
    assert "AI Disclosure Annex" in text
    assert "wirecard" in text
    assert "gpt-judge-1" in text and "gpt-fast-2" in text
    assert "cfi-1.4.0" in text


def test_disclosure_annex_french() -> None:
    annex = DisclosureAnnex(deal_id="d1", models_by_category={"judgment": "m"})
    text = _flat(disclosure_annex_pdf(annex, language="fr"))
    assert "Annexe de divulgation IA" in text


def test_vendor_security_pack_retention_from_config(monkeypatch) -> None:
    monkeypatch.setenv("AUDIT_RETENTION_YEARS", "10")
    pack = vendor_security_pack()
    assert pack["version"]
    assert "10 years" in pack["answers"]["data_retention"]


def test_vendor_security_pack_endpoint() -> None:
    from fany_output.api.app import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    resp = client.get("/compliance/vendor-security-pack")
    assert resp.status_code == 200
    body = json.loads(resp.content)
    assert "answers" in body and "tenancy_isolation" in body["answers"]
    # PDF variant renders.
    pdf = client.get("/compliance/vendor-security-pack", params={"format": "pdf"})
    assert pdf.content[:4] == b"%PDF"
