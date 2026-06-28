"""Contradiction: news contradicting a reported figure -> CONTRADICTS edge.

Covers the AGENTS_03 success criterion: "On a fixture where a news article
contradicts a reported figure, the linker creates a CONTRADICTS edge."
"""

from __future__ import annotations

from fany_graph.run import ExtractionPipeline

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    NEWS_DOC_ULID,
    InMemoryDocumentLoader,
)


def test_news_contradicting_figure_creates_contradicts_edge(
    registry,
    ifrs,
    tracker,
    embedder,
    judgment_fn_fixture,
    annual_report_payload,
    news_contradiction_payload,
) -> None:
    loader = InMemoryDocumentLoader(
        {
            ANNUAL_DOC_ULID: annual_report_payload,
            NEWS_DOC_ULID: news_contradiction_payload,
        }
    )
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )
    progress = pipeline.run(DEAL_ID)
    assert progress.status == "completed"
    assert progress.to_dict()["counts"]["external_signals"] >= 1
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    contradicts = [e for e in result["edges"] if e.get("type") == "CONTRADICTS"]
    assert contradicts, "expected a CONTRADICTS edge"
    edge = contradicts[0]
    assert edge.get("confidence") is not None
    assert edge.get("quote")
    assert any(
        word in edge["quote"].lower()
        for word in ("overstated", "inconsistent", "contradict", "dispute")
    )


def test_external_signal_node_has_provenance(
    registry,
    ifrs,
    tracker,
    embedder,
    judgment_fn_fixture,
    annual_report_payload,
    news_contradiction_payload,
) -> None:
    loader = InMemoryDocumentLoader(
        {
            ANNUAL_DOC_ULID: annual_report_payload,
            NEWS_DOC_ULID: news_contradiction_payload,
        }
    )
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )
    pipeline.run(DEAL_ID)
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    signals = [n for n in result["nodes"] if n["label"] == "ExternalSignal"]
    assert signals, "expected an ExternalSignal node"
    signal = signals[0]
    assert signal["source_document_ulid"] == NEWS_DOC_ULID
    assert signal["page"] == 1
