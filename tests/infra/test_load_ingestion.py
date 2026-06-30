"""Load test: 50-page PDF within 60s SLA (D3, PRD SLA target).

Gated by REQUIRES_LOAD_TEST=1. Run via `make load-test`.
Requires the ingestion service running at INGESTION_URL.
"""

from __future__ import annotations

import io
import os
import time

import pytest

pytestmark = pytest.mark.load

INGESTION_URL = os.environ.get("INGESTION_URL", "http://localhost:8081")


def _generate_50_page_pdf() -> bytes:
    """Generate a minimal 50-page PDF for load testing."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(50):
        c.drawString(72, 700, f"Page {i + 1} — Financial statement data for load testing")
        c.drawString(72, 680, f"Revenue: EUR {1_000_000 + i * 50_000:,.0f}")
        c.drawString(72, 660, f"EBITDA: EUR {200_000 + i * 10_000:,.0f}")
        c.drawString(72, 640, "Operating expenses include non-recurring restructuring costs.")
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.mark.skipif(
    os.environ.get("REQUIRES_LOAD_TEST") != "1",
    reason="set REQUIRES_LOAD_TEST=1 to run load tests",
)
def test_ingestion_50_page_pdf_within_60s() -> None:
    """PRD SLA: a 50-page PDF must be ingested within 60 seconds."""
    import httpx

    pdf_bytes = _generate_50_page_pdf()
    assert len(pdf_bytes) > 0

    start = time.perf_counter()
    resp = httpx.post(
        f"{INGESTION_URL}/ingest/upload",
        files={"file": ("load_test_50p.pdf", pdf_bytes, "application/pdf")},
        data={"deal_id": "load-test-deal", "doc_type": "financial_statement"},
        timeout=90.0,
    )
    elapsed = time.perf_counter() - start

    assert resp.status_code in (200, 201, 202), f"Upload failed: {resp.status_code} {resp.text}"
    assert elapsed < 60.0, f"SLA breached: {elapsed:.1f}s > 60s"
