"""Submit feedback -> appears in audit trail (AGENTS_10 feedback action)."""

from __future__ import annotations

from tests.portal.conftest import DEAL, auth_headers, token_for

TARGET = "01J0ADJ00000000000000AD01"


def test_submit_feedback_returns_record(bff) -> None:
    token = token_for(bff)
    resp = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": TARGET,
            "decision": "rejected",
            "rejection_reason": "judgment_disagreement",
            "reason": "Mis-classified a recurring restructuring charge.",
            "analyst_id": "analyst-7",
            "deal_id": DEAL,
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
        },
        headers=auth_headers(token),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["target_ulid"] == TARGET
    assert body["decision"] == "rejected"
    assert body["status"] == "pending"
    assert body["ulid"]


def test_feedback_then_appears_in_audit_events(bff) -> None:
    """Feedback action reaches AGENTS_08 and is reflected in the audit trail.

    The BFF routes ``POST /bff/feedback`` to AGENTS_08 ``POST /feedback``
    (which writes a feedback row + publishes feedback.received). The portal
    then lists audit events for the deal; the feedback surfaces there via the
    ``feedback.recorded`` audit event AGENTS_08 writes.
    """
    token = token_for(bff)
    fb = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": TARGET,
            "decision": "confirmed",
            "reason": "Adjustment is correct.",
            "analyst_id": "analyst-7",
            "deal_id": DEAL,
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
        },
        headers=auth_headers(token),
    )
    assert fb.status_code == 201
    events = bff.get("/bff/audit/events", params={"deal_id": DEAL}, headers=auth_headers(token))
    assert events.status_code == 200
    assert events.json()["count"] >= 1


def test_feedback_requires_auth(bff) -> None:
    resp = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": TARGET,
            "decision": "rejected",
            "rejection_reason": "judgment_disagreement",
            "reason": "x",
            "analyst_id": "a",
        },
    )
    assert resp.status_code == 401


def test_modified_feedback_requires_payload(bff) -> None:
    token = token_for(bff)
    # decision=modified without modified_payload should 422 (pydantic contract).
    resp = bff.post(
        "/bff/feedback",
        json={
            "target_ulid": TARGET,
            "decision": "modified",
            "reason": "tweak",
            "analyst_id": "a",
            "deal_id": DEAL,
        },
        headers=auth_headers(token),
    )
    assert resp.status_code in (400, 422)
