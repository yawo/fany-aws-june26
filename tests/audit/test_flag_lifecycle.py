"""test_flag_lifecycle: flags -> fieldwork (AGENTS_22).

A flag moves ``open -> assigned -> in_review -> resolved``. Every change writes
an audit envelope; a ``rejected`` resolution feeds the AGENTS_04 feedback loop
(one mechanism, two products).
"""

from __future__ import annotations

DEAL = "01J0DEAL000000000000000001"
FLAG = "01J0FLG00000000000000FL01"


def test_assign_then_list_by_assignee(client) -> None:
    r = client.put(
        f"/deals/{DEAL}/flags/{FLAG}/status",
        json={"status": "assigned", "analyst_id": "vp@fund", "assignee": "assoc@fund"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "assigned"
    assert r.json()["assignee"] == "assoc@fund"

    r = client.get(f"/deals/{DEAL}/flags", params={"assignee": "assoc@fund"})
    assert [f["flag_id"] for f in r.json()] == [FLAG]
    # A different assignee sees nothing.
    assert client.get(f"/deals/{DEAL}/flags", params={"assignee": "nobody"}).json() == []


def test_resolve_rejected_emits_feedback_and_audit(client) -> None:
    r = client.put(
        f"/deals/{DEAL}/flags/{FLAG}/status",
        json={
            "status": "resolved_rejected",
            "rejection_reason": "judgment_disagreement",
            "analyst_id": "vp@fund",
            "resolution_note": "false positive: disclosed in note 14",
            "rule_id": "cfi.related_party.acquirer",
            "rule_version": "1.0.0",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "resolved_rejected"
    assert body["resolved_at"] is not None

    # The rejection reached the feedback loop (AGENTS_04 consumes this).
    fb = client.get("/feedback", params={"deal_id": DEAL}).json()
    assert any(f["target_ulid"] == FLAG and f["decision"] == "rejected" for f in fb)

    # ...and the status change is in the audit trail.
    events = client.get(
        "/audit/events", params={"deal_id": DEAL, "event_type": "flag.status_changed"}
    ).json()["events"]
    assert any(e["output_ref"] == FLAG for e in events)


def test_priced_in_resolution_is_not_rule_feedback(client) -> None:
    client.put(
        f"/deals/{DEAL}/flags/{FLAG}/status",
        json={"status": "resolved_priced_in", "analyst_id": "vp@fund"},
    )
    # priced_in is a deal-economics call, not a verdict on the rule -> no feedback.
    fb = client.get("/feedback", params={"deal_id": DEAL}).json()
    assert all(f["target_ulid"] != FLAG for f in fb)
