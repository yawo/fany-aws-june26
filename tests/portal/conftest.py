"""Shared fixtures for portal/BFF tests (AGENTS_10).

Hermetic: every upstream service is an httpx MockTransport that returns canned
JSON. No live ingestion/graph/agents/models/audit/output containers needed.
"""

from __future__ import annotations

import json
import os

# The BFF dev-token mint (POST /bff/auth/token) is dev-only (P1-1); pin the
# env so the portal suite is self-contained rather than relying on another
# package's conftest to set it first.
os.environ.setdefault("FANY_ENV", "dev")

import httpx
import pytest
from fany_portal import PortalSettings, create_app
from fany_portal.clients import (
    AdminClient,
    AgentsClient,
    AuditClient,
    AuthClient,
    DashboardClient,
    GraphClient,
    IngestionClient,
    ModelsClient,
    OutputClient,
)
from fastapi.testclient import TestClient

DEAL = "01J0DEAL000000000000000001"
ADMIN_USER = "admin-1"
SCREENING_DEAL = "01J0DEAL000000000000000009"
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
    if url.endswith("/request-list") and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "deal_id": url.split("/")[2], "items": [{"kind": "annual_report"}],
                "text": "Requested documents:\n- annual_report",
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
    if url.startswith("/deals/") and url.endswith("/mode") and request.method == "GET":
        deal = url.split("/")[2]
        mode = "screening" if deal == SCREENING_DEAL else "full"
        return httpx.Response(200, json={"deal_id": deal, "mode": mode})
    if url.endswith("/progress") and "/runs/" in url and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "run_id": RUN_ID,
                "stages": [{"stage": "ingested", "ts": "2026-01-01T00:00:00Z"}],
                "current_stage": "ingested",
                "stages_total": 6,
                "stages_done": 1,
                "preliminary_flags": [],
                "complete": False,
            },
        )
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
    if url.endswith("/meeting-pack"):
        return httpx.Response(
            200, content=b"%PDF-1.4\n%%EOF", headers={"content-type": "application/pdf"}
        )
    if url.endswith("/shares") and request.method == "POST":
        return httpx.Response(
            201,
            json={"id": "01J0SHARE0000000000000001", "token": "tok", "url": "/shares/tok",
                  "expires_at": "2026-07-12T00:00:00Z"},
        )
    if url.endswith("/shares") and request.method == "GET":
        return httpx.Response(
            200,
            json=[{
                "id": "01J0SHARE0000000000000001", "deal_id": DEAL, "artifact": "one_page",
                "recipient_email": "lender@bank.com", "watermark": True,
                "created_at": "2026-07-05T00:00:00Z", "expires_at": "2026-07-12T00:00:00Z",
                "revoked": False, "access_count": 14, "last_access": "2026-07-05T09:30:00Z",
            }],
        )
    if "/shares/" in url and request.method == "DELETE":
        return httpx.Response(204)
    if url.startswith("/output/ebitda-bridge/"):
        return httpx.Response(
            200,
            json={
                "deal_id": DEAL,
                "steps": [
                    {"label": "Reported EBITDA", "value": 0, "cumulative": 1000,
                     "adjustment_id": None},
                    {"label": "Adj: related-party rent", "value": 3200, "cumulative": 4200,
                     "adjustment_id": "01J0ADJ00000000000000AD01"},
                    {"label": "Adjusted EBITDA", "value": 0, "cumulative": 4200,
                     "adjustment_id": None},
                ],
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
    # AGENTS_20 evidence + page render.
    if url.startswith("/evidence/document/"):
        # A tiny valid PNG (1x1) is enough for the BFF passthrough test.
        import base64

        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42m" "NkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
        )
        return httpx.Response(200, content=png, headers={"content-type": "image/png"})
    if url.startswith("/evidence/"):
        return httpx.Response(
            200,
            json={
                "adjustment_id": url.split("/")[-1],
                "deal_id": DEAL,
                "rule_id": "cfi.lease.capitalisation",
                "rule_version": "1.0.0",
                "confidence": 0.9,
                "source_refs": [
                    {"document_id": DOC_ULID, "page": 47, "bbox": [10, 20, 30, 40],
                     "quote": "lease commitments"}
                ],
            },
        )
    # AGENTS_22 flag lifecycle.
    if "/flags/" in url and url.endswith("/status") and request.method == "PUT":
        body = json.loads(request.content.decode("utf-8") or "{}")
        return httpx.Response(
            200,
            json={
                "flag_id": url.split("/")[-2],
                "deal_id": DEAL,
                "status": body.get("status", "assigned"),
                "assignee": body.get("assignee"),
                "resolution_note": body.get("resolution_note"),
                "resolved_at": None,
                "updated_at": "2026-01-01T00:00:00Z",
            },
        )
    if url.startswith("/deals/") and url.endswith("/flags") and request.method == "GET":
        return httpx.Response(
            200,
            json=[{
                "flag_id": "01J0FLG00000000000000FL01", "deal_id": DEAL, "status": "open",
                "assignee": None, "resolution_note": None, "resolved_at": None,
                "updated_at": "2026-01-01T00:00:00Z",
            }],
        )
    # AGENTS_21 deal Q&A.
    if url.endswith("/qa") and request.method == "POST":
        return httpx.Response(
            200,
            json={
                "question": "x", "deal_id": DEAL, "answer": "Cited answer.",
                "citations": [{"document_id": DOC_ULID, "page": 47, "quote": "q"}],
                "confidence": 0.8, "found": True,
            },
        )
    if url.endswith("/qa/history") and request.method == "GET":
        return httpx.Response(200, json=[])
    if url == "/audit/export":
        return httpx.Response(
            201,
            json={
                "deal_id": DEAL,
                "schema_version": "1.0.0",
                "exported_at": "2026-01-01T00:00:00Z",
                "count": 2,
                "events": [
                    {
                        "ulid": "01J0EV000000000000000001",
                        "rules_version": "cfi-1.4.0",
                        "extractor_version": "extract-2.1.0",
                        "agent_version": "agents-3.0.0",
                    },
                    {
                        "ulid": "01J0EV000000000000000002",
                        "rules_version": "cfi.expense.add_back.one_off-1.2.1",
                    },
                ],
                "signature": "sig",
                "signed_by": "portal-bff",
                "download_url": f"/audit/export/{DEAL}/download",
            },
        )
    # --- dashboard (AGENTS_12) ---
    if url == "/dashboard/summary":
        return httpx.Response(
            200,
            json={
                "principal_id": "analyst-1",
                "deals_total": 3,
                "active": 2,
                "completed": 1,
                "credits_used": 3,
                "credits_remaining": 7,
                "license_tier": "professional",
                "generated_at": "2026-01-01T00:00:00Z",
                "degraded": [],
            },
        )
    if url == "/dashboard/pipeline":
        return httpx.Response(
            200,
            json={
                "principal_id": "analyst-1",
                "columns": [
                    {
                        "status": "in_progress",
                        "deals": [
                            {
                                "deal_id": "01J0DEAL000000000000000001",
                                "client_id": "client-7",
                                "company": "client-7",
                                "last_activity": "2026-01-01T00:00:00Z",
                                "ebitda_delta_pct": 0.10,
                                "latest_run_id": "01J0RUN0000000000000000001",
                                "latest_signal": "Proceed",
                            }
                        ],
                    },
                    {"status": "pending", "deals": []},
                    {"status": "completed", "deals": []},
                ],
                "generated_at": "2026-01-01T00:00:00Z",
                "degraded": [],
            },
        )
    if url.startswith("/dashboard/recent-analyses"):
        return httpx.Response(
            200,
            json={
                "principal_id": "analyst-1",
                "analyses": [
                    {
                        "deal_id": "01J0DEAL000000000000000001",
                        "client_id": "client-7",
                        "company": "client-7",
                        "run_id": "01J0RUN0000000000000000001",
                        "finished_at": "2026-01-01T00:00:00Z",
                        "signal": "Proceed",
                        "confidence": 0.82,
                        "one_page_pdf_url": "/output/01J0DEAL000000000000000001/one_page.pdf",
                    }
                ],
                "generated_at": "2026-01-01T00:00:00Z",
                "degraded": [],
            },
        )
    if url == "/dashboard/usage":
        return httpx.Response(
            200,
            json={
                "principal_id": "analyst-1",
                "license_tier": "professional",
                "deals_this_quarter": 2,
                "deals_included": 10,
                "overage_deals": 0,
                "credits_used": 2,
                "credits_remaining": 8,
                "generated_at": "2026-01-01T00:00:00Z",
                "degraded": [],
            },
        )
    # --- portfolio monitoring (AGENTS_27) ---
    if url == "/portfolio/companies" and request.method == "POST":
        body = json.loads(request.content.decode("utf-8") or "{}")
        return httpx.Response(
            201,
            json={
                "id": "c-new", "fund_id": body.get("fund_id"), "name": body.get("name"),
                "currency": "EUR", "status": body.get("status", "active"),
            },
        )
    if url == "/portfolio/companies" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "fund_id": request.url.params.get("fund_id"),
                "companies": [{
                    "id": "c1", "fund_id": request.url.params.get("fund_id"), "name": "Acme",
                    "currency": "EUR", "status": "active",
                    "sparkline": [
                        {"period": "2026-Q1", "adjusted_ebitda": 100},
                        {"period": "2026-Q2", "adjusted_ebitda": 120},
                    ],
                    "drift_flags": [{
                        "kind": "recurring_one_off", "identity": "restructuring",
                        "rationale": "One-off restructuring", "quarters": 3,
                        "periods": ["2026-Q1", "2026-Q2", "2026-Q3"], "materiality": "high",
                    }],
                    "latest_delta": None,
                }],
            },
        )
    if url == "/portfolio/billing":
        return httpx.Response(
            200,
            json={
                "fund_id": request.url.params.get("fund_id"),
                "active_companies": 12, "company_months": 12.0, "charge_cents": 960000,
            },
        )
    if url.endswith("/snapshot") and request.method == "POST":
        company_id = url.split("/")[2]
        # Mirrors the real dashboard: the store enforces the fund boundary and
        # 404s a company outside the caller's fund (only c1 is in the grid).
        if company_id != "c1" or not request.url.params.get("fund_id"):
            return httpx.Response(404, json={"detail": "unknown portfolio company"})
        body = json.loads(request.content.decode("utf-8") or "{}")
        return httpx.Response(
            201,
            json={
                "company_id": company_id, "period": body.get("period"),
                "deal_id": body.get("deal_id"), "created_at": "2026-01-01T00:00:00Z",
                "adjusted_financials": body.get("adjusted_financials"),
            },
        )
    if url.endswith("/snapshots") and request.method == "GET":
        company_id = url.split("/")[2]
        if company_id != "c1" or not request.url.params.get("fund_id"):
            return httpx.Response(404, json={"detail": "unknown portfolio company"})
        return httpx.Response(
            200,
            json={
                "company_id": company_id,
                "snapshots": [
                    {"company_id": company_id, "period": "2026-Q1",
                     "adjusted_financials": {"deal_id": "d", "run_id": "r1",
                        "reported": {"deal_id": "d", "ebitda": 2_000_000.0},
                        "adjusted": {"deal_id": "d", "ebitda": 2_000_000.0},
                        "adjustments": [], "flags": [], "confidence": 1.0}},
                    {"company_id": company_id, "period": "2026-Q2",
                     "adjusted_financials": {"deal_id": "d", "run_id": "r2",
                        "reported": {"deal_id": "d", "ebitda": 2_100_000.0},
                        "adjusted": {"deal_id": "d", "ebitda": 2_100_000.0},
                        "adjustments": [], "flags": [], "confidence": 1.0}},
                ],
            },
        )
    # --- compliance (AGENTS_30) ---
    if url.endswith("/offboard") and request.method == "POST":
        return httpx.Response(
            200,
            json={"deal_id": url.split("/")[2], "documents_purged": 3, "audit_retained": True},
        )
    if url.endswith("/request-list") and request.method == "POST":
        return httpx.Response(200, content=b"%PDF-req", headers={"content-type": "application/pdf"})
    if url.endswith("/disclosure-annex") and request.method == "POST":
        return httpx.Response(200, content=b"%PDF-annex", headers={"content-type": "application/pdf"})
    if url == "/compliance/vendor-security-pack":
        return httpx.Response(200, content=b"%PDF-pack", headers={"content-type": "application/pdf"})
    if url.endswith("/diff/memo") and request.method == "POST":
        return httpx.Response(200, content=b"%PDF-memo", headers={"content-type": "application/pdf"})
    # --- admin role lookup (RBAC): ADMIN_USER is admin, everyone else analyst
    if url == "/admin/users" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "users": [{"id": ADMIN_USER, "role": "admin"}],
                "total": 1,
                "page": 1,
                "limit": 200,
            },
        )
    # --- auth (AGENTS_15) ---
    if url == "/auth/login" and request.method == "POST":
        body = json.loads(request.content.decode("utf-8") or "{}")
        if body.get("password") != "correct-horse":
            return httpx.Response(401, json={"detail": "invalid credentials"})
        return httpx.Response(
            200,
            json={
                "access_token": "auth-jwt",
                "refresh_token": "auth-refresh",
                "token_type": "bearer",
                "expires_in": 900,
                "user": {
                    "id": "user-42",
                    "email": body.get("email", "a@b.co"),
                    "role": "admin" if body.get("email") == "admin@b.co" else "analyst",
                    "organization_id": "org-9",
                },
            },
        )
    if url == "/auth/google" and request.method == "GET":
        return httpx.Response(
            302, headers={"location": "https://accounts.google.com/o/oauth2/v2/auth?x=1"}
        )
    if url == "/auth/google/callback" and request.method == "GET":
        return httpx.Response(
            200,
            json={
                "access_token": "auth-jwt",
                "refresh_token": "auth-refresh",
                "token_type": "bearer",
                "expires_in": 900,
                "is_new_user": True,
                "user": {
                    "id": "user-google",
                    "email": "g@b.co",
                    "role": "analyst",
                    "organization_id": "org-9",
                },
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
def dashboard(transport: httpx.MockTransport) -> DashboardClient:
    return DashboardClient("http://dashboard", transport=transport)


@pytest.fixture
def auth(transport: httpx.MockTransport) -> AuthClient:
    return AuthClient("http://auth", transport=transport)


@pytest.fixture
def bff(
    ingestion: IngestionClient,
    graph: GraphClient,
    agents: AgentsClient,
    models: ModelsClient,
    audit: AuditClient,
    output: OutputClient,
    dashboard: DashboardClient,
    auth: AuthClient,
    transport: httpx.MockTransport,
) -> TestClient:
    app = create_app(
        ingestion=ingestion,
        graph=graph,
        agents=agents,
        models=models,
        audit=audit,
        output=output,
        dashboard=dashboard,
        auth_client=auth,
        admin_client=AdminClient("http://admin", transport=transport),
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
