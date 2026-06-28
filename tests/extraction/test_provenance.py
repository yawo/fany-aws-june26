"""Provenance: every written node has source refs.

Covers the AGENTS_03 success criterion: "Every written node has non-null
source_document_ulid and page."
"""

from __future__ import annotations

from fany_graph.run import ExtractionPipeline
from fany_graph.schema import NodeLabel

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    NEWS_DOC_ULID,
    InMemoryDocumentLoader,
)

#: Extracted entity labels that must carry provenance (AGENTS_03).
_EXTRACTED = {
    NodeLabel.LINE_ITEM.value,
    NodeLabel.FOOTNOTE.value,
    NodeLabel.DISCLOSURE.value,
    NodeLabel.MANAGEMENT_STATEMENT.value,
    NodeLabel.EXTERNAL_SIGNAL.value,
}


def test_every_extracted_node_has_source_refs(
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
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=200)
    extracted = [n for n in result["nodes"] if n["label"] in _EXTRACTED]
    assert extracted, "expected extracted nodes"
    for node in extracted:
        assert node.get("source_document_ulid"), f"{node['label']} missing source_document_ulid"
        assert node.get("page") is not None, f"{node['label']} missing page"
        assert node.get("extractor_version"), f"{node['label']} missing extractor_version"


def test_sourced_from_edges_connect_source_documents(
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
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=200)
    sourced = [e for e in result["edges"] if e.get("type") == "SOURCED_FROM"]
    assert sourced, "expected SOURCED_FROM edges anchoring extracted nodes"
