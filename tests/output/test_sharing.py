"""test_sharing: expiring share links + access log + watermark (AGENTS_26).

A shared deal PDF must: carry the recipient's watermark, log every open, and
die on expiry or revocation. Expired/unknown tokens return 404 (not 403) so a
probe cannot tell "expired" from "never existed".
"""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

from fany_output.api.app import create_app
from fany_output.pack_service import NullPackStore
from fany_output.sharing import ShareStore, watermark_pdf
from fastapi.testclient import TestClient

DEAL = "01J0DEAL000000000000000001"


def _one_page_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 720, "Wirecard one-pager")
    c.save()
    return buf.getvalue()


def _client_with_pdf() -> TestClient:
    store = NullPackStore()
    store.put_pdf(DEAL, "one_page", _one_page_pdf())
    return TestClient(create_app(store=store))


def test_create_serve_and_log_access() -> None:
    client = _client_with_pdf()
    r = client.post(
        f"/deals/{DEAL}/shares",
        json={"artifact": "one_page", "recipient_email": "lender@bank.com"},
    )
    assert r.status_code == 201
    token = r.json()["token"]
    share_id = r.json()["id"]

    # Open the link twice.
    for _ in range(2):
        resp = client.get(f"/shares/{token}")
        assert resp.status_code == 200
        assert resp.content[:4] == b"%PDF"

    listing = client.get(f"/deals/{DEAL}/shares").json()
    row = next(s for s in listing if s["id"] == share_id)
    assert row["access_count"] == 2
    assert row["last_access"] is not None
    assert "token" not in row  # never leak the token in the listing


def test_revoked_link_is_dead() -> None:
    client = _client_with_pdf()
    r = client.post(
        f"/deals/{DEAL}/shares", json={"artifact": "one_page", "recipient_email": "x@y.com"}
    )
    token, share_id = r.json()["token"], r.json()["id"]
    assert client.get(f"/shares/{token}").status_code == 200

    assert client.delete(f"/deals/{DEAL}/shares/{share_id}").status_code == 204
    assert client.get(f"/shares/{token}").status_code == 404


def test_expired_link_returns_404() -> None:
    store = ShareStore()
    link = store.create(
        DEAL, artifact="one_page", recipient_email="x@y.com", expires_in_days=1
    )
    # Force expiry into the past.
    link.expires_at = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    assert store.resolve(link.token) is None


def test_watermark_preserves_page_count_and_pdf() -> None:
    from pypdf import PdfReader

    original = _one_page_pdf()
    stamped = watermark_pdf(original, "lender@bank.com · deal-1 · 2026-07-04")
    assert stamped[:4] == b"%PDF"
    assert len(PdfReader(io.BytesIO(stamped)).pages) == 1


def test_watermark_footer_disclosure_renders() -> None:
    from pypdf import PdfReader

    stamped = watermark_pdf(
        _one_page_pdf(),
        "lender@bank.com · deal-1 · 2026-07-04 09:00 UTC",
        footer="Confidential — shared with lender@bank.com via Fany. Not for redistribution.",
    )
    text = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(stamped)).pages)
    assert "Confidential" in text
    assert "Not for redistribution" in text


def test_watermark_passthrough_on_non_pdf() -> None:
    junk = b"not a pdf"
    assert watermark_pdf(junk, "x") == junk
