"""Client-facing rules changelog (AGENTS_29 — Moat 2 transparency).

Gate: the changelog renders the requesting fund's own contribution count,
distinct from the anonymous total.
"""

from __future__ import annotations

from fany_rules.api.app import create_app
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
from fany_rules.store import InMemoryRuleStore
from fastapi.testclient import TestClient

OUR_DEAL = "01J0DEAL0000000000000000A1"
THEIR_DEAL = "01J0DEAL0000000000000000B1"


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
    return TestClient(create_app(runner=runner))


def _feedback(client: TestClient, deal_id: str) -> None:
    rule = client.get("/rules/releases/current").json()["rules"][0]
    resp = client.post(
        "/rules/feedback",
        json={
            "rule_id": rule["id"],
            "rule_version": rule["version"],
            "decision": "modified",
            "reason": "tightened the threshold",
            "analyst_id": "analyst-1",
            "deal_id": deal_id,
        },
    )
    assert resp.status_code in (200, 201)


def test_changelog_attributes_your_fund_contribution() -> None:
    client = _client()
    # Two validations from our fund, one from another.
    _feedback(client, OUR_DEAL)
    _feedback(client, OUR_DEAL)
    _feedback(client, THEIR_DEAL)

    body = client.get("/rules/changelog", params={"deal_ids": OUR_DEAL}).json()
    assert body["release_version"] == "1.0.0"
    assert body["total_validations"] == 3
    assert body["your_validations"] == 2
    assert body["engine_updates"] == 3  # all 'modified'
    assert all("yours" in e for e in body["entries"])
    yours_marked = [e for e in body["entries"] if e["yours"]]
    assert len(yours_marked) == 2


def test_changelog_without_deal_ids_is_anonymous_total() -> None:
    client = _client()
    _feedback(client, OUR_DEAL)
    body = client.get("/rules/changelog").json()
    assert body["total_validations"] == 1
    assert body["your_validations"] == 0
