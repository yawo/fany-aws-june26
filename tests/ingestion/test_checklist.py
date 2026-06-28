"""Checklist auto-updates on upload; missing entries stay missing."""

from __future__ import annotations

from fany_ingestion import classify, extract

from tests.ingestion.conftest import make_text_pdf


def test_upload_auto_marks_checklist_received(registry) -> None:
    deal = registry.create_deal(client_id="client-1")
    registry.set_checklist(
        deal.ulid,
        ["annual_report", "interim", "audit_opinion"],
    )
    content = make_text_pdf("Annual Report 2023 of ACME GmbH")
    extraction = extract(content, "annual_report.pdf")
    classification = classify("Annual Report 2023 of ACME GmbH")
    registry.ingest(
        filename="annual_report.pdf",
        content=content,
        mime="application/pdf",
        client_id="client-1",
        deal_id=deal.ulid,
        classification=classification,
        extraction=extraction,
    )
    cov = registry.coverage(deal.ulid)
    received_kinds = {a["kind"] for a in cov["analysed"]}
    assert "annual_report" in received_kinds
    missing_kinds = {m["kind"] for m in cov["missing"]}
    assert "interim" in missing_kinds
    assert "audit_opinion" in missing_kinds
    assert "annual_report" not in missing_kinds


def test_checklist_status_transitions(registry) -> None:
    deal = registry.create_deal(client_id="client-1")
    registry.set_checklist(deal.ulid, ["interim"])
    registry.patch_checklist(deal.ulid, "interim", "requested")
    cov = registry.coverage(deal.ulid)
    assert any(r["kind"] == "interim" for r in cov["requested"])
    assert all(m["kind"] != "interim" for m in cov["missing"])
