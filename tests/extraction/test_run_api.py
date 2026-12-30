"""Extraction run API: POST /extraction/run + GET /extraction/runs/{run_id}.

Covers the AGENTS_03 published contract:
    POST /extraction/run -> {deal_id, run_id, status}
    GET  /extraction/runs/{run_id} -> progress + counts
"""

from __future__ import annotations

from fany_graph import create_app
from fany_graph.run import DocumentRecord, ExtractionPipeline, RunTracker
from fastapi.testclient import TestClient

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    NEWS_DOC_ULID,
    InMemoryDocumentLoader,
)


def _client(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload, news_payload=None
) -> TestClient:
    docs = {ANNUAL_DOC_ULID: annual_report_payload}
    if news_payload is not None:
        docs[NEWS_DOC_ULID] = news_payload
    loader = InMemoryDocumentLoader(docs)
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


def test_post_extraction_run_returns_run_id_and_status(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    r = client.post(
        "/extraction/run",
        json={"deal_id": DEAL_ID, "jurisdiction": "FR"},
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["deal_id"] == DEAL_ID
    assert body["run_id"]
    assert body["status"] in {"running", "extracted", "linked", "completed"}


def test_get_extraction_run_status(
    registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload
) -> None:
    client = _client(registry, ifrs, embedder, judgment_fn_fixture, annual_report_payload)
    run = client.post("/extraction/run", json={"deal_id": DEAL_ID, "jurisdiction": "FR"}).json()
    r = client.get(f"/extraction/runs/{run['run_id']}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_id"] == run["run_id"]
    assert body["deal_id"] == DEAL_ID
    assert body["status"] == "completed"
    assert body["documents"] == 1
    assert body["counts"]["line_items"] >= 1
    assert body["nodes_written"] >= 1
    # Linker edge metadata shape: {relation, confidence, evidence:[...]}
    result = registry.query(deal_id=DEAL_ID, depth=3, limit=100)
    for edge in result["edges"]:
        if edge.get("type") in {"QUALIFIES", "CONTRADICTS", "EXPLAINS"}:
            assert edge.get("confidence") is not None
            assert edge.get("quote") is not None


def test_get_extraction_run_unknown_returns_404(registry, ifrs) -> None:
    app = create_app(registry=registry)
    app.state.run_tracker = RunTracker()
    client = TestClient(app)
    r = client.get("/extraction/runs/01UNKNOWNRUNID0000000000")
    assert r.status_code == 404


def test_extraction_relations_endpoint(registry, ifrs) -> None:
    app = create_app(registry=registry)
    client = TestClient(app)
    r = client.get("/extraction/relations")
    assert r.status_code == 200
    assert set(r.json()["relations"]) == {"QUALIFIES", "CONTRADICTS", "EXPLAINS"}


def test_zero_line_item_document_recorded_in_errors(
    registry, ifrs, embedder, judgment_fn_fixture
) -> None:
    """A not-yet-extracted document is named in errors, never silent."""
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: {}})
    tracker = RunTracker()
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
    )
    progress = pipeline.run(
        DEAL_ID,
        documents=[
            DocumentRecord(
                document_ulid=ANNUAL_DOC_ULID,
                deal_id=DEAL_ID,
                kind="annual_report",
                jurisdiction="FR",
                payload={},
                status="uploaded",
                filename="comptes.pdf",
            )
        ],
    )
    assert progress.line_items == 0
    assert any(
        ANNUAL_DOC_ULID in e and "empty extraction payload" in e for e in progress.errors
    ), progress.errors
