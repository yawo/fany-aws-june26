"""Extraction run API contract (AGENTS_03).

AGENTS_03 publishes:
    POST /extraction/run?deal_id=... -> {deal_id, run_id, status}
    GET  /extraction/runs/{run_id}   -> progress + counts
    Linker edge metadata: {relation, confidence, evidence:[{document_ulid, page, quote}]}

These tests pin the published contract shape, including the query-string form
``POST /extraction/run?deal_id=...`` and resumability via ``?run_id=``.
"""

from __future__ import annotations

from fany_graph import create_app
from fany_graph.run import ExtractionPipeline, RunTracker
from fastapi.testclient import TestClient

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    InMemoryDocumentLoader,
)


def _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload) -> TestClient:
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: annual_report_payload})
    tracker = RunTracker()
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )
    app = create_app(registry=registry)
    app.state.pipeline = pipeline
    app.state.run_tracker = tracker
    return TestClient(app)


def test_post_extraction_run_with_deal_id_query_string(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    # AGENTS_03 contract: POST /extraction/run?deal_id=...
    r = client.post(f"/extraction/run?deal_id_query={DEAL_ID}", json={})
    assert r.status_code == 202, r.text
    body = r.json()
    assert set(body.keys()) == {
        "deal_id",
        "run_id",
        "status",
        "documents",
        "counts",
        "errors",
    }
    assert body["counts"]["line_items"] >= 1
    assert body["errors"] == []
    assert body["deal_id"] == DEAL_ID
    assert body["run_id"]
    assert body["status"] in {"running", "extracted", "linked", "completed"}


def test_post_extraction_run_requires_deal_id(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    # No deal_id in body or query -> 422.
    r = client.post("/extraction/run", json={"jurisdiction": "FR"})
    assert r.status_code == 422


def test_post_extraction_run_resumes_with_run_id(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    first = client.post(f"/extraction/run?deal_id_query={DEAL_ID}", json={}).json()
    nodes_after_first = registry.count()
    edges_after_first = len(registry.store._edges)
    # Resume the same run_id: idempotent, no duplicate nodes/edges.
    resumed = client.post(
        f"/extraction/run?deal_id_query={DEAL_ID}&run_id={first['run_id']}", json={}
    ).json()
    assert resumed["run_id"] == first["run_id"]
    assert resumed["status"] == "completed"
    assert registry.count() == nodes_after_first
    assert len(registry.store._edges) == edges_after_first


def test_linker_edge_metadata_shape(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    run = client.post(f"/extraction/run?deal_id_query={DEAL_ID}", json={}).json()
    progress = client.get(f"/extraction/runs/{run['run_id']}").json()
    assert progress["status"] == "completed"
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    relation_edges = [
        e for e in result["edges"] if e.get("type") in {"QUALIFIES", "CONTRADICTS", "EXPLAINS"}
    ]
    assert relation_edges, "expected at least one linker edge"
    edge = relation_edges[0]
    # AGENTS_03: linker edge metadata {relation, confidence, evidence:[...]}.
    assert edge.get("confidence") is not None
    assert edge.get("quote")
    # Evidence is written as a list of {document_ulid, page, quote} dicts.
    evidence = edge.get("evidence") or []
    assert isinstance(evidence, list)
    if evidence:
        first_ev = evidence[0]
        assert "document_ulid" in first_ev
        assert "page" in first_ev
        assert "quote" in first_ev
