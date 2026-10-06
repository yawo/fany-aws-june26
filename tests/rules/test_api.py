"""HTTP API contract tests for the rules service (AGENTS_04).

Covers the published contracts:
  - GET /rules/releases/current -> {version, rules[]}
  - POST /rules/feedback request/response schema
  - POST /rules/run?deal_id=... -> Adjustment[] + Flag[]
  - POST /rules/export-training gated by TRAINING_EXPORT_ENABLED=false -> 503
"""

from __future__ import annotations

from fany_rules.api.app import create_app
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
from fany_rules.store import InMemoryRuleStore
from fastapi.testclient import TestClient


def _client() -> TestClient:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    keys = [r.key for r in store.list_rules()]
    store.create_release("1.0.0", keys, notes="CFI base release")
    store.activate_release("1.0.0")
    runner = RulesRunner(
        store=store, audit_bus=NullAuditBus(), feedback_stream=NullFeedbackStream()
    )
    app = create_app(runner=runner)
    return TestClient(app)


def test_current_release_returns_versioned_ruleset() -> None:
    client = _client()
    resp = client.get("/rules/releases/current")
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] == "1.0.0"
    assert body["active"] is True
    assert len(body["rules"]) >= 15
    # Each rule carries the audit contract fields.
    for rule in body["rules"]:
        assert rule["id"]
        assert rule["version"]
        assert rule["ifrs_ref"]
        assert rule["action"]["type"] in {"adjustment", "flag"}


def test_run_endpoint_emits_adjustments_and_flags() -> None:
    client = _client()
    graph = {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000AA",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": 250_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 4,
                "extra": {"one_off": True, "one_off_amount": 50_000.0},
            }
        ],
        "edges": [],
    }
    resp = client.post("/rules/run?deal_id=01J0DEAL000000000000000001", json={"graph_slice": graph})
    assert resp.status_code == 200
    body = resp.json()
    assert body["release_version"] == "1.0.0"
    assert body["adjustments"]
    assert body["audit_events"]


def test_feedback_endpoint_rejected_stages_new_version() -> None:
    client = _client()
    resp = client.post(
        "/rules/feedback",
        json={
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.2.0",
            "decision": "rejected",
            "reason": "mis-classified",
            "analyst_id": "analyst-7",
            "deal_id": "01J0DEAL000000000000000001",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["new_rule_version"]
    # Active release unchanged.
    current = client.get("/rules/releases/current").json()
    assert current["version"] == "1.0.0"
    assert ("cfi.expense.add_back.one_off", "1.2.0") in [
        tuple(k) for k in current["rules"] and [(r["id"], r["version"]) for r in current["rules"]]
    ]


def test_training_export_gated_by_default() -> None:
    client = _client()
    resp = client.post(
        "/rules/export-training?deal_id=01J0DEAL000000000000000001",
        json={"graph_slice": {"nodes": [], "edges": []}},
    )
    assert resp.status_code == 503
    assert "TRAINING_EXPORT_ENABLED" in resp.json()["detail"]


def test_health_endpoints() -> None:
    client = _client()
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_sec_ingest_endpoint_stages_drafts() -> None:
    """FULL_REVIEW_1 E2: POST /rules/sec/ingest runs the on-disk corpus ingestion."""
    client = _client()
    resp = client.post("/rules/sec/ingest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["letters"] >= 5
    assert body["stored"] == body["candidates"]
    assert not body["errors"]
    # The drafts are queryable via GET /rules?status=draft (never enter a release unreviewed).
    drafts = client.get("/rules", params={"status": "draft"}).json()["rules"]
    assert len(drafts) >= 5
    for rule in drafts:
        assert rule["source"] == "sec"
        assert rule["status"] == "draft"
