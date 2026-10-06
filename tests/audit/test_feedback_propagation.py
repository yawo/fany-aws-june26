"""test_feedback_propagation: feedback.received -> AGENTS_04 stages new version (AGENTS_08).

AGENTS_08 success criterion: "POST /feedback (reject) propagates to AGENTS_04
and creates a pending rule version; the feedback itself is auditable."

The bidirectional contract is event-bus only (docs/history/EXEC.md Wave 4: no direct HTTP
from AGENTS_08 -> AGENTS_04). AGENTS_08 publishes ``feedback.received`` to the
Redis stream; AGENTS_04 subscribes and calls its own ``record_feedback``
internally. This test wires the AGENTS_08 publisher to an in-process AGENTS_04
subscriber (the production subscriber is a Redis consumer; here we simulate it
in-process to prove the payload shape is consumable end-to-end).
"""

from __future__ import annotations

from typing import Any

from fany_config import FeedbackDecision, FeedbackRequest, RejectionReason
from fany_rules.pack import default_data_root, load_pack
from fany_rules.rule import FeedbackRequest as RulesFeedbackRequest
from fany_rules.rule import RuleStatus
from fany_rules.store import InMemoryRuleStore

TARGET = "01J0ADJ00000000000000AD01"
RULE_ID = "cfi.expense.add_back.one_off"
RULE_VERSION = "1.2.0"


class FakeRulesSubscriber:
    """Simulates the AGENTS_04 Redis-stream subscriber in-process.

    The production subscriber reads ``feedback.received`` entries from the
    ``fany:feedback`` Redis stream and calls
    ``RulesRunner.record_feedback``. Here we replay the captured payloads
    straight into an in-memory rules store to prove the contract is consumable.
    """

    def __init__(self, store: InMemoryRuleStore) -> None:
        self._store = store

    def consume(self, payload: dict[str, Any]) -> str | None:
        req = RulesFeedbackRequest(
            rule_id=payload["rule_id"],
            rule_version=payload["rule_version"],
            decision=payload["decision"],
            reason=payload["reason"],
            analyst_id=payload["analyst_id"],
            deal_id=payload.get("deal_id"),
        )
        record = self._store.record_feedback(req)
        return record.new_rule_version


def _seeded_rules_store() -> InMemoryRuleStore:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    return store


def test_rejected_feedback_propagates_and_stages_pending_rule_version(
    store, feedback_stream, feedback_pipeline
) -> None:
    rules_store = _seeded_rules_store()
    subscriber = FakeRulesSubscriber(rules_store)

    # AGENTS_08 receives practitioner feedback + publishes feedback.received.
    record = feedback_pipeline.submit(
        FeedbackRequest(
            target_ulid=TARGET,
            decision=FeedbackDecision.REJECTED,
            reason="Mis-classified a recurring restructuring charge.",
            analyst_id="analyst-7",
            deal_id="01J0DEAL000000000000000001",
            rule_id=RULE_ID,
            rule_version=RULE_VERSION,
            rejection_reason=RejectionReason.JUDGMENT_DISAGREEMENT,
        )
    )
    assert feedback_stream.published

    # AGENTS_04 consumes the published payload (no direct HTTP).
    new_version = subscriber.consume(feedback_stream.published[0])
    assert new_version is not None

    # A new pending rule version was staged (DRAFT), active release untouched.
    staged = rules_store.get_rule(RULE_ID, new_version)
    assert staged is not None
    assert staged.status is RuleStatus.DRAFT
    assert staged.version != RULE_VERSION

    # The feedback itself is auditable (AGENTS_08 audit row written).
    audit_events = store.list_events(event_type="feedback.received")
    assert len(audit_events) == 1
    assert audit_events[0].extra["rule_id"] == RULE_ID

    # Mark the feedback processed now that AGENTS_04 has staged the version.
    updated = feedback_pipeline.mark_processed(record.ulid, new_rule_version=new_version)
    assert updated is not None
    assert updated.status == "processed"
    assert updated.new_rule_version == new_version
    assert feedback_pipeline.pending() == []
