"""test_feedback: reject -> feedback.received published + audit row (AGENTS_08).

AGENTS_08 success criterion: "POST /feedback (reject) propagates to AGENTS_04
and creates a pending rule version; the feedback itself is auditable."

This test asserts the AGENTS_08 side: the feedback.received event is published
to the Redis stream (captured by the in-memory stub) AND a feedback.recorded
audit row is written. The AGENTS_04 subscription side is exercised in
tests/audit/test_feedback_propagation.py (it stages a new pending rule version
via the rules runner, mirroring the production subscriber).
"""

from __future__ import annotations

from fany_config import FeedbackDecision, FeedbackRequest, RejectionReason

TARGET = "01J0ADJ00000000000000AD01"


def _req(decision: FeedbackDecision = FeedbackDecision.REJECTED) -> FeedbackRequest:
    return FeedbackRequest(
        target_ulid=TARGET,
        decision=decision,
        reason="Mis-classified a recurring restructuring charge.",
        analyst_id="analyst-7",
        deal_id="01J0DEAL000000000000000001",
        rule_id="cfi.expense.add_back.one_off",
        rule_version="1.0.0",
        rejection_reason=(
            RejectionReason.JUDGMENT_DISAGREEMENT if decision is FeedbackDecision.REJECTED else None
        ),
    )


def test_reject_publishes_feedback_received_event(
    store, feedback_stream, feedback_pipeline
) -> None:
    record = feedback_pipeline.submit(_req())
    assert record.decision is FeedbackDecision.REJECTED
    assert record.status == "pending"
    assert len(feedback_stream.published) == 1
    payload = feedback_stream.published[0]
    assert payload["event"] == "feedback.received"
    assert payload["decision"] == "rejected"
    assert payload["rule_id"] == "cfi.expense.add_back.one_off"
    assert payload["rule_version"] == "1.0.0"
    assert payload["analyst_id"] == "analyst-7"
    assert payload["feedback_ulid"] == record.ulid


def test_feedback_is_auditable(store, feedback_pipeline) -> None:
    """The feedback itself must be part of the audit trail (auditable feedback)."""
    feedback_pipeline.submit(_req())
    feedback_events = store.list_events(event_type="feedback.received")
    assert len(feedback_events) == 1
    audit = feedback_events[0]
    assert audit.actor == "fany-audit"
    assert audit.input_ref == TARGET
    assert audit.extra["decision"] == "rejected"
    assert audit.extra["analyst_id"] == "analyst-7"
    assert audit.extra["reason"]


def test_pending_queue_lists_unprocessed(store, feedback_pipeline) -> None:
    feedback_pipeline.submit(_req(FeedbackDecision.CONFIRMED))
    feedback_pipeline.submit(_req(FeedbackDecision.REJECTED))
    pending = feedback_pipeline.pending()
    assert len(pending) == 2
    assert all(r.status == "pending" for r in pending)


def test_mark_processed_moves_out_of_pending(store, feedback_pipeline) -> None:
    record = feedback_pipeline.submit(_req())
    updated = feedback_pipeline.mark_processed(record.ulid, new_rule_version="1.0.1")
    assert updated is not None
    assert updated.status == "processed"
    assert updated.new_rule_version == "1.0.1"
    assert feedback_pipeline.pending() == []


def test_http_feedback_endpoint_publishes_and_audits(client, feedback_stream, store) -> None:
    r = client.post("/feedback", json=_req().model_dump(mode="json"))
    assert r.status_code == 201
    body = r.json()
    assert body["decision"] == "rejected"
    assert body["status"] == "pending"
    # feedback.received published to the stream.
    assert len(feedback_stream.published) == 1
    assert feedback_stream.published[0]["decision"] == "rejected"
    # audit row written.
    assert store.list_events(event_type="feedback.received")
    # pending queue.
    pending = client.get("/feedback/pending").json()
    assert len(pending) == 1
    assert pending[0]["target_ulid"] == TARGET


def test_modified_feedback_requires_payload() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        FeedbackRequest(
            target_ulid=TARGET,
            decision=FeedbackDecision.MODIFIED,
            reason="tightened",
            analyst_id="a1",
        )
