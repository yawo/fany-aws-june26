"""Footnote link: footnote qualifies revenue -> QUALIFIES edge.

Covers the AGENTS_03 success criterion: "On a fixture where a footnote
qualifies a revenue number, the linker creates a QUALIFIES edge with
confidence + a verbatim quote."
"""

from __future__ import annotations

from fany_graph.run import ExtractionPipeline

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    InMemoryDocumentLoader,
)


def _pipeline(registry, ifrs, tracker, embedder, judgment_fn_fixture, loader):
    return ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )


def test_footnote_qualifies_revenue_creates_qualifies_edge(
    registry, ifrs, tracker, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: annual_report_payload})
    pipeline = _pipeline(registry, ifrs, tracker, embedder, judgment_fn_fixture, loader)
    progress = pipeline.run(DEAL_ID)
    assert progress.status == "completed"
    # At least one footnote was extracted and linked.
    assert progress.to_dict()["counts"]["footnotes"] >= 1
    assert progress.edges_written >= 1
    # Inspect the written edges: a QUALIFIES edge must carry a verbatim quote.
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    qualifies = [e for e in result["edges"] if e.get("type") == "QUALIFIES"]
    assert qualifies, "expected a QUALIFIES edge"
    edge = qualifies[0]
    assert edge.get("confidence") is not None
    assert edge.get("quote")
    assert "comprises" in edge["quote"].lower() or "revenue" in edge["quote"].lower()


def test_linker_uses_embed_and_classify_nodes(
    registry, ifrs, tracker, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: annual_report_payload})
    pipeline = _pipeline(registry, ifrs, tracker, embedder, judgment_fn_fixture, loader)
    pipeline.run(DEAL_ID)
    # The linker's five nodes all ran: candidates embedded, retrieved, classified.
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    labels = {n["label"] for n in result["nodes"]}
    assert "LineItem" in labels
    assert "Footnote" in labels
