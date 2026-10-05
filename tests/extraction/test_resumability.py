"""Resumability: kill mid-run, restart -> completes, no duplicate nodes.

Covers the AGENTS_03 success criterion: "A failed mid-run resumes from last
checkpoint without re-writing existing nodes (idempotent on
(source_ulid, page, label))."

We simulate a kill by running the pipeline once, then re-running it on the
same fixture. Because extracted nodes derive a deterministic ULID from their
provenance key and edges are MERGE'd on (from, to, type), the second run
must not duplicate nodes or edges.
"""

from __future__ import annotations

from fany_graph.run import ExtractionPipeline

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    InMemoryDocumentLoader,
)


def _build_pipeline(registry, ifrs, tracker, embedder, judgment_fn_fixture, payload):
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: payload})
    return ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )


def test_rerun_does_not_duplicate_nodes(
    registry, ifrs, tracker, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    pipeline = _build_pipeline(
        registry, ifrs, tracker, embedder, judgment_fn_fixture, annual_report_payload
    )
    first = pipeline.run(DEAL_ID)
    assert first.status == "completed"
    nodes_after_first = registry.count()
    edges_after_first = len(registry.store._edges)

    # Simulate a resume: re-run the same fixture (a killed run restart picks
    # up the same documents and re-invokes the linker).
    second = pipeline.run(DEAL_ID, run_id=first.run_id)
    assert second.status == "completed"
    # No duplicate nodes: deterministic ULIDs make writes idempotent.
    assert registry.count() == nodes_after_first
    # No duplicate edges: write_edge MERGEs on (from, to, type).
    assert len(registry.store._edges) == edges_after_first


def test_idempotent_on_provenance_key(registry, ifrs) -> None:
    from fany_graph.ids import deterministic_id
    from fany_graph.schema import NodeLabel

    payload = {
        "label": NodeLabel.LINE_ITEM,
        "name": "Revenue",
        "canonical_ifrs": "Revenue",
        "source_document_ulid": "01J0DOC00000000000000000001",
        "page": 4,
        "deal_id": "01J0DEAL000000000000000001",
    }
    node_a, created_a = registry.write_extracted(dict(payload))
    node_b, created_b = registry.write_extracted(dict(payload))
    # Same deterministic ULID; second write returns the existing node.
    assert node_a.ulid == node_b.ulid
    assert created_a is True
    assert created_b is False
    # The ULID is derived purely from the provenance key; for line items the
    # key also carries the reported label + period, so two periods (or two
    # labels mapping to one canonical) on one page are distinct facts.
    expected = deterministic_id(
        source="01J0DOC00000000000000000001",
        page=4,
        label="LineItem",
        canonical_ifrs="Revenue||",
    )
    assert node_a.ulid == expected
    later, created = registry.write_extracted({**payload, "period": "2018"})
    assert created is True
    assert later.ulid != node_a.ulid
