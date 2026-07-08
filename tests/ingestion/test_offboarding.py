"""Deal offboarding: purge documents, retain audit + benchmark (AGENTS_30).

Gate: offboarding deletes the deal's document blobs and reports that the audit
trail and anonymised benchmark aggregates are retained.
"""

from __future__ import annotations

from fany_ingestion.registry import DocumentRegistry

from tests.ingestion.conftest import make_text_pdf


def _ingest(registry: DocumentRegistry, deal_id: str, text: str):
    return registry.ingest(
        filename=f"{text}.pdf",
        content=make_text_pdf(text),
        mime="application/pdf",
        client_id="client-1",
        deal_id=deal_id,
    )


def test_offboard_purges_documents_and_reports_carveout(registry: DocumentRegistry) -> None:
    deal = "01J0DEAL0000000000000000ZZ"
    _ingest(registry, deal, "Annual Report 2023")
    _ingest(registry, deal, "Interim H1 2023")
    assert registry.coverage(deal)["counts"]["analysed"] == 2

    manifest = registry.offboard_deal(deal)
    assert manifest["documents_purged"] == 2
    assert manifest["audit_trail_retained"] is True
    assert manifest["benchmark_observations_retained"] is True
    # The document blobs are gone.
    assert registry.coverage(deal)["counts"]["analysed"] == 0


def test_offboard_empty_deal_is_noop(registry: DocumentRegistry) -> None:
    manifest = registry.offboard_deal("01J0DEAL0000000000000000NO")
    assert manifest["documents_purged"] == 0
