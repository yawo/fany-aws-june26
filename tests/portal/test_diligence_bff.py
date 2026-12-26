"""DD Milestone 2: BFF forwards diligence; explicit run context wins."""

from __future__ import annotations

import json

import httpx
from fany_portal import create_app
from fany_portal.clients import AgentsClient, SettingsClient
from fastapi.testclient import TestClient

from tests.portal.conftest import DEAL, auth_headers, token_for


def test_explicit_diligence_not_overwritten_by_settings_defaults() -> None:
    captured: dict[str, object] = {}

    def settings_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "analysis_defaults": {
                    "depth": "deep",
                    "diligence": {"workflow": "full_dd", "context": {"currency": "USD"}},
                }
            },
        )

    def agents_handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode() or "{}")
        return httpx.Response(
            201,
            json={
                "run_id": "01J0RUN0000000000000000009",
                "deal_id": DEAL,
                "status": "completed",
                "confidence": 0.8,
                "adjusted_financials": {},
                "started_at": "2026-01-01T00:00:00Z",
                "finished_at": "2026-01-01T00:01:00Z",
                "diligence": {"workflow": "financial_dd"},
            },
        )

    app = create_app(
        settings_client=SettingsClient(
            "http://settings", transport=httpx.MockTransport(settings_handler)
        ),
        agents=AgentsClient("http://agents", transport=httpx.MockTransport(agents_handler)),
    )
    client = TestClient(app)
    token = token_for(client)
    explicit = {"workflow": "financial_dd", "context": {"currency": "EUR"}}
    resp = client.post(
        f"/bff/agents/run?deal_id={DEAL}",
        json={"diligence": explicit},
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["diligence"] == explicit  # snapshot, not settings default
    assert body["depth"] == "deep"  # other defaults still apply
    assert resp.json()["diligence"] == {"workflow": "financial_dd"}


# --- DD Milestone 5: finding review BFF + audit append ---------------------

RUN = "01J0RUN0000000000000000001"
FINDING = "01J0FIND000000000000000001"
OTHER_DEAL = "01J0DEAL000000000000000002"


def _review_app(captured: dict, *, changed: bool = True):
    from fany_portal.clients import AuditClient

    def agents_handler(request: httpx.Request) -> httpx.Response:
        captured.setdefault("agents_calls", []).append(
            (request.method, request.url.path, json.loads(request.content or b"{}"))
        )
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "deal_id": DEAL,
                    "run_id": RUN,
                    "diligence_result": {"findings": [{"id": FINDING, "status": "proposed"}]},
                },
            )
        return httpx.Response(
            200,
            json={
                "deal_id": DEAL,
                "run_id": RUN,
                "previous_status": "proposed",
                "changed": changed,
                "finding": {
                    "id": FINDING,
                    "status": "accepted",
                    "reviewer": "analyst-1",
                    "reviewer_note": "checked",
                    "reviewed_at": "2026-12-26T12:00:00+00:00",
                    "source_refs": [{"document_id": "01J0DOC0000000000000000001", "page": 3}],
                    "related_adjustment_ulids": ["01J0ADJ0000000000000000001"],
                    "related_flag_ulids": [],
                },
            },
        )

    def audit_handler(request: httpx.Request) -> httpx.Response:
        captured.setdefault("audit_calls", []).append(
            (request.method, request.url.path, json.loads(request.content or b"{}"))
        )
        return httpx.Response(201, json={"ulid": "01J0EVT0000000000000000001", "status": "appended"})

    return create_app(
        agents=AgentsClient("http://agents", transport=httpx.MockTransport(agents_handler)),
        audit=AuditClient("http://audit", transport=httpx.MockTransport(audit_handler)),
    )


def test_review_bff_authorized_patch_appends_audit() -> None:
    captured: dict = {}
    client = TestClient(_review_app(captured))
    token = token_for(client, deal_ids=[DEAL])
    resp = client.patch(
        f"/bff/deals/{DEAL}/runs/{RUN}/diligence/findings/{FINDING}",
        json={"status": "accepted", "reviewer_note": "checked"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["changed"] is True
    # Reviewer stamped from principal, never the browser.
    _, _, agents_body = captured["agents_calls"][0]
    assert agents_body == {
        "status": "accepted",
        "reviewer": "analyst-1",
        "reviewer_note": "checked",
    }
    # Exactly one audit event, actor/run/finding/prev/new, no excerpts.
    assert len(captured["audit_calls"]) == 1
    _, path, audit_body = captured["audit_calls"][0]
    assert path == "/audit/events"
    event = audit_body["event"]
    assert event["event"] == "diligence.finding_reviewed"
    assert event["actor"] == "analyst-1"
    assert event["deal_id"] == DEAL
    assert event["extra"]["run_id"] == RUN
    assert event["extra"]["finding_id"] == FINDING
    assert event["extra"]["previous_status"] == "proposed"
    assert event["extra"]["new_status"] == "accepted"
    assert "01J0DOC0000000000000000001" in event["source_refs"]
    assert "quote" not in json.dumps(event)


def test_review_bff_duplicate_appends_no_audit() -> None:
    captured: dict = {}
    client = TestClient(_review_app(captured, changed=False))
    token = token_for(client, deal_ids=[DEAL])
    resp = client.patch(
        f"/bff/deals/{DEAL}/runs/{RUN}/diligence/findings/{FINDING}",
        json={"status": "accepted"},
        headers=auth_headers(token),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["changed"] is False
    assert "audit_calls" not in captured


def test_review_bff_cross_deal_403_and_unauth_401() -> None:
    captured: dict = {}
    client = TestClient(_review_app(captured))
    token = token_for(client, deal_ids=[OTHER_DEAL])
    for method, url in (
        ("GET", f"/bff/deals/{DEAL}/runs/{RUN}/diligence"),
        ("PATCH", f"/bff/deals/{DEAL}/runs/{RUN}/diligence/findings/{FINDING}"),
    ):
        resp = client.request(
            method, url, json={"status": "accepted"}, headers=auth_headers(token)
        )
        assert resp.status_code == 403, (method, resp.text)
    assert "agents_calls" not in captured  # upstream never called
    assert client.get(f"/bff/deals/{DEAL}/runs/{RUN}/diligence").status_code == 401


def test_review_bff_rejects_reviewer_and_fact_edits() -> None:
    captured: dict = {}
    client = TestClient(_review_app(captured))
    token = token_for(client, deal_ids=[DEAL])
    for extra in ({"reviewer": "mallory"}, {"analyst_id": "mallory"}, {"amount": 1.0},
                  {"source_refs": []}):
        resp = client.patch(
            f"/bff/deals/{DEAL}/runs/{RUN}/diligence/findings/{FINDING}",
            json={"status": "accepted", **extra},
            headers=auth_headers(token),
        )
        assert resp.status_code == 422, (extra, resp.text)
    assert "agents_calls" not in captured


def test_get_diligence_bff() -> None:
    captured: dict = {}
    client = TestClient(_review_app(captured))
    token = token_for(client, deal_ids=[DEAL])
    resp = client.get(
        f"/bff/deals/{DEAL}/runs/{RUN}/diligence", headers=auth_headers(token)
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["diligence_result"]["findings"][0]["id"] == FINDING
