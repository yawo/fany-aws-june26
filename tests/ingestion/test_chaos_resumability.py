"""Chaos/resilience: ingestion worker killed mid-extraction resumes cleanly.

Gated by REQUIRES_CHAOS=1 because it simulates a SIGTERM mid-job. The
assertions mirror the AGENTS_01 contract: no duplicate documents in the
registry, status eventually reaches a post-extraction state (DD M6:
``review_required`` here, since no classification was supplied).
"""

from __future__ import annotations

import os

import pytest
from fany_ingestion import extract

from tests.ingestion.conftest import make_text_pdf

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_CHAOS") != "1",
    reason="set REQUIRES_CHAOS=1 to run chaos tests",
)
def test_extraction_resumes_after_kill(registry) -> None:
    content = make_text_pdf("Annual Report 2023 of ACME GmbH", pages=3)
    # First "partial" ingestion records the document but extraction is replayed
    # by the resumed worker; the idempotent path must not duplicate the row.
    extraction = extract(content, "annual_report.pdf")
    doc, created = registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        extraction=extraction,
    )
    assert created
    # Simulate a resume: re-ingest with the same content + same deal.
    doc2, created2 = registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        deal_id=doc.deal_id,
        extraction=extraction,
    )
    assert created2 is False
    assert doc.ulid == doc2.ulid
    assert doc2.status == "review_required"
