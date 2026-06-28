"""GET /documents/{deal_id}/coverage returns correct counts."""

from __future__ import annotations

from fany_ingestion import classify, create_app, extract
from fastapi.testclient import TestClient

from tests.ingestion.conftest import make_text_pdf


def test_coverage_counts(registry) -> None:
    deal = registry.create_deal(client_id="client-1")
    registry.set_checklist(
        deal.ulid, ["annual_report", "interim", "audit_opinion", "covenant_compliance"]
    )
    registry.patch_checklist(deal.ulid, "covenant_compliance", "not_applicable")
    registry.patch_checklist(deal.ulid, "interim", "requested")

    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    registry.ingest(
        filename="ar.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        deal_id=deal.ulid,
        classification=classify("Annual Report 2023 of ACME GmbH"),
        extraction=extract(content, "ar.pdf"),
    )

    client = TestClient(create_app(registry=registry))
    r = client.get(f"/documents/{deal.ulid}/coverage")
    assert r.status_code == 200
    body = r.json()
    counts = body["counts"]
    assert counts["analysed"] == 1
    assert counts["missing"] == 1  # audit_opinion
    assert counts["requested"] == 1  # interim
    assert counts["not_applicable"] == 1  # covenant_compliance
    assert counts["checklist_types"] == 4
