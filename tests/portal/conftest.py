"""Shared fixtures for portal/BFF tests (AGENTS_10).

Hermetic: every upstream service is an httpx MockTransport that returns canned
JSON. No live ingestion/graph/agents/models/audit/output containers needed.
"""

from __future__ import annotations

import json

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import (
    AgentsClient,
    AuditClient,
    GraphClient,
    IngestionClient,
    ModelsClient,
    OutputClient,
)
from fastapi.testclient import TestClient

DEAL = "01J0DEAL000000000000000001"
DOC_ULID = "01J0DOC0000000000000000001"
RUN_ID = "01J0RUN0000000000000000001"
MODEL_RUN = "01J0MOD0000000000000000001"


def _handler(request: httpx.Request) -> httpx.Response:
    url = request.url.path
    # --- ingestion ---
    if url == "/documents" and request.method == "POST":
        return httpx.Response(
            201,
            json={
                "document_ulid": DOC_ULID,
                "deal_id": DEAL,
                "kind": "annual_report",
                "status": "received",
                "created": True,
                "extraction_url": f"/documents/{DOC_ULID}/extraction",
            },
        )
    if url == "/documents" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "documents": [
                    {
                        "ulid": DOC_ULID,
                        "deal_id": DEAL,
                        "kind": "annual_report",
                        "filename": "annual.pdf",
                        "status": "extracted",
                    }
                ]
            },
        )
    if url.startswith("/documents/") and request.method == "GET" and url.endswith("/extraction"):
        return httpx.Response(200, json={"text_blocks": [], "tables": []})
    if url.startswith("/documents/") and url.endswith("/checklist") and request.method == "POST":
        return httpx.Response(
            201,
            json={
                "deal_id": DEAL,
                "checklist": [
                    {"kind": "annual_report", "status": "missing"},
                    {"kind": "interim", "status": "missing"},
                ],
            },
        )
    if "/checklist/" in url and request.method == "PATCH":
        kind = url.rstrip("/").split("/")[-1]
        return httpx.Response(200, json={"deal_id": DEAL, "kind": kind, "status": "requested"})
    if url.endswith("/coverage") and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "deal_id": DEAL,
                "analysed": [{"ulid": DOC_ULID, "kind": "annual_report"}],
                "missing": [{"kind": "interim"}],
                "requested": [],
                "not_applicable": [],
                "counts": {"analysed": 1, "missing": 1, "requested": 0, "not_applicable": 0},
            },
        )
    if url.startswith("/documents/") and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "ulid": DOC_ULID,
                "deal_id": DEAL,
                "filename": "annual.pdf",
                "kind": "annual_report",
                "status": "extracted",
            },
        )
    # --- graph ---
    if url == "/graph/query":
        return httpx.Response(
            200,
            json={
                "nodes": [{"ulid": "01J0NOD", "label": "Company", "name": "ACME"}],
                "edges": [{"from": "01J0NOD", "to": "01J0RP", "type": "REPORTS"}],
                "count": 1,
                "total": 1,
                "depth": 1,
                "limit": 100,
                "offset": 0,
            },
        )
    # --- agents ---
    if url == "/agents/run" and request.method == "POST":
        return httpx.Response(
            201,
            json={
                "run_id": RUN_ID,
                "deal_id": DEAL,
                "status": "completed",
                "confidence": 0.82,
                "adjusted_financials": {"adjustments": []},
                "started_at": "2026-01-01T00:00:00Z",
                "finished_at": "2026-01-01T00:01:00Z",
            },
        )
    if url.startswith("/agents/runs/") and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "run_id": RUN_ID,
                "deal_id": DEAL,
                "status": "completed",
                "started_at": "2026-01-01T00:00:00Z",
                "finished_at": "2026-01-01T00:01:00Z",
                "dispatched": ["expense"],
                "failed_agents": [],
                "results_count": 1,
                "adjusted_financials": {"adjustments": []},
                "confidence": 0.82,
                "transitions": [{"event": "run.started"}],
            },
        )
    if url == "/agents/runs":
        return httpx.Response(200, json={"runs": [], "count": 0})
    # --- models ---
    if url == "/models/dcf":
        return httpx.Response(
            201,
            json={
                "run_id": MODEL_RUN,
                "deal_id": DEAL,
                "equity_value": 12_000_000.0,
                "enterprise_value": 12_000_000.0,
                "wacc": 0.09,
                "components": {},
                "scenarios": [],
                "assumptions": {"assumptions": []},
                "sensitivity": [],
                "snapshot_version": "v20260101",
            },
        )
    if url == "/models/lbo":
        return httpx.Response(
            201,
            json={"run_id": MODEL_RUN, "deal_id": DEAL, "irr": 0.22, "moic": 2.1, "scenarios": []},
        )
    if url.startswith("/models/") and url.endswith("/excel"):
        return httpx.Response(
            200,
            content=b"PK\x03\x04",
            headers={
                "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            },
        )
    # --- output ---
    if url == "/output/pack":
        return httpx.Response(
            201,
            json={
                "deal_id": DEAL,
                "one_page_pdf_url": f"/output/{DEAL}/one_page.pdf",
                "analysis_pack_pdf_url": f"/output/{DEAL}/analysis_pack.pdf",
                "audit_json_url": f"/output/{DEAL}/audit.json",
                "excel_url": f"/models/{MODEL_RUN}/excel",
                "generated_at": "2026-01-01T00:00:00Z",
                "template_version": "1.0.0",
            },
        )
    if url.endswith("/simulator"):
        return httpx.Response(
            200,
            json={
                "deal_id": DEAL,
                "model": "dcf",
                "recompute_endpoint": f"/models/dcf?deal_id={DEAL}",
                "knobs": [
                    {
                        "key": "growth",
                        "label": "Revenue growth",
                        "unit": "%",
                        "default": 0.03,
                        "min": -0.1,
                        "max": 0.2,
                        "step": 0.005,
                        "source": "analyst_override:dcf.growth",
                    }
                ],
                "output_keys": ["equity_value", "enterprise_value"],
                "template_version": "1.0.0",
            },
        )
    if url.endswith(".pdf"):
        return httpx.Response(
            200, content=b"%PDF-1.4\n%%EOF", headers={"content-type": "application/pdf"}
        )
    # --- audit ---
    if url == "/feedback" and request.method == "POST":
        body = json.loads(request.content.decode("utf-8") or "{}")
        return httpx.Response(
            201,
            json={
                "ulid": "01J0FBK0000000000000000001",
                "target_ulid": body.get("target_ulid", ""),
                "decision": body.get("decision", "rejected"),
                "reason": body.get("reason", ""),
                "analyst_id": body.get("analyst_id", ""),
                "deal_id": body.get("deal_id"),
                "rule_id": body.get("rule_id"),
                "rule_version": body.get("rule_version"),
                "ts": "2026-01-01T00:00:00Z",
                "status": "pending",
            },
        )
    if url == "/audit/events":
        return httpx.Response(
            200,
            json={
                "deal_id": DEAL,
                "count": 1,
                "events": [
                    {
                        "ulid": "01J0AEV0000000000000000001",
                        "event": "rule.fired",
                        "actor": "rules",
                        "ts": "2026-01-01T00:00:00Z",
                        "deal_id": DEAL,
                        "confidence": 0.8,
                    }
                ],
            },
        )
    if url.startswith("/audit/trace/"):
        return httpx.Response(
            200,
            json={
                "entity_ulid": url.split("/")[-1],
                "deal_id": DEAL,
                "chain": [],
                "source_documents": [],
                "audit_events": [],
            },
        )
    if url == "/audit/export":
        return httpx.Response(
            201,
            json={
                "deal_id": DEAL,
                "schema_version": "1.0.0",
                "exported_at": "2026-01-01T00:00:00Z",
                "count": 0,
                "signature": "sig",
                "signed_by": "portal-bff",
                "download_url": f"/audit/export/{DEAL}/download",
            },
        )
    return httpx.Response(404, json={"error": f"unmocked {request.method} {url}"})


def _mock_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_handler)


@pytest.fixture
def settings() -> PortalSettings:
    return PortalSettings()


@pytest.fixture
def transport() -> httpx.MockTransport:
    return _mock_transport()


@pytest.fixture
def ingestion(transport: httpx.MockTransport) -> IngestionClient:
    return IngestionClient("http://ingestion", transport=transport)


@pytest.fixture
def graph(transport: httpx.MockTransport) -> GraphClient:
    return GraphClient("http://graph", transport=transport)


@pytest.fixture
def agents(transport: httpx.MockTransport) -> AgentsClient:
    return AgentsClient("http://agents", transport=transport)


@pytest.fixture
def models(transport: httpx.MockTransport) -> ModelsClient:
    return ModelsClient("http://models", transport=transport)


@pytest.fixture
def audit(transport: httpx.MockTransport) -> AuditClient:
    return AuditClient("http://audit", transport=transport)


@pytest.fixture
def output(transport: httpx.MockTransport) -> OutputClient:
    return OutputClient("http://output", transport=transport)


@pytest.fixture
def bff(
    ingestion: IngestionClient,
    graph: GraphClient,
    agents: AgentsClient,
    models: ModelsClient,
    audit: AuditClient,
    output: OutputClient,
) -> TestClient:
    app = create_app(
        ingestion=ingestion,
        graph=graph,
        agents=agents,
        models=models,
        audit=audit,
        output=output,
    )
    return TestClient(app)


def token_for(
    client: TestClient,
    *,
    user_id: str = "analyst-1",
    client_id: str = "client-7",
    deal_ids: list[str] | None = None,
) -> str:
    resp = client.post(
        "/bff/auth/token",
        json={"user_id": user_id, "client_id": client_id, "deal_ids": deal_ids or []},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
