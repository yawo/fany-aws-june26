"""Feedback consumer: ``fany:feedback`` stream -> AGENTS_04 stages pending version.

Closes FULL_REVIEW_1 E3 (rules side). The bidirectional contract is event-bus
only (docs/history/EXEC.md Wave 4: no direct HTTP from AGENTS_08 -> AGENTS_04). AGENTS_08
publishes ``feedback.received`` to the ``fany:feedback`` Redis stream; the
rules ``RedisFeedbackConsumer`` drains that stream and calls
``RulesRunner.record_feedback`` so a new pending rule version is staged.

This hermetic test injects a fake Redis client (``FakeRedis``) so the consumer
contract is exercised end-to-end without a live container. The production
path is gated by ``REQUIRES_INFRA=1`` against the real container (see
``tests/infra``).
"""

from __future__ import annotations

import json
from typing import Any

from fany_rules.consumer import (
    FEEDBACK_STREAM,
    NullFeedbackConsumer,
    RedisFeedbackConsumer,
    _to_feedback_request,
    build_feedback_consumer,
)
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import RulesRunner
from fany_rules.store import InMemoryRuleStore

RULE_ID = "cfi.expense.add_back.one_off"
RULE_VERSION = "1.2.0"


class FakeRedis:
    """In-memory redis-py-shaped stub supporting xadd/xreadgroup/xack/xgroup_create.

    Only the subset ``RedisFeedbackConsumer`` touches is implemented; the rest
    raises so a contract drift in the consumer surfaces loudly.
    """

    def __init__(self) -> None:
        self.streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self.groups: dict[str, set[str]] = {}
        self.acked: set[tuple[str, str]] = set()

    def xgroup_create(self, stream: str, group: str, id: str = "0", mkstream: bool = False) -> None:
        if mkstream and stream not in self.streams:
            self.streams[stream] = []
        self.groups.setdefault(stream, set()).add(group)

    def xadd(self, stream: str, fields: dict[str, str]) -> str:
        msg_id = str(len(self.streams.setdefault(stream, [])) + 1)
        self.streams[stream].append((msg_id, dict(fields)))
        return msg_id

    def xreadgroup(
        self, group: str, consumer: str, streams: dict[str, str], count: int, block: int
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]]:
        out: list[tuple[str, list[tuple[str, dict[str, str]]]]] = []
        for stream, _id in streams.items():
            pending = [m for m in self.streams.get(stream, []) if (stream, m[0]) not in self.acked]
            batch = pending[:count]
            if batch:
                out.append((stream, batch))
        return out

    def xack(self, stream: str, group: str, *msg_ids: str) -> int:
        for mid in msg_ids:
            self.acked.add((stream, mid))
        return len(msg_ids)


def _seeded_runner() -> RulesRunner:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    return RulesRunner(store=store)


def _publish_feedback(fake: FakeRedis, payload: dict[str, Any]) -> None:
    fake.xadd(FEEDBACK_STREAM, {"event": json.dumps(payload, sort_keys=True)})


def test_null_consumer_is_noop() -> None:
    assert NullFeedbackConsumer().poll_once() == 0


def test_build_feedback_consumer_returns_null_without_redis() -> None:
    runner = _seeded_runner()
    assert isinstance(build_feedback_consumer(runner, redis_url=None), NullFeedbackConsumer)


def test_to_feedback_request_maps_canonical_fields() -> None:
    req = _to_feedback_request(
        {
            "event": "feedback.received",
            "rule_id": RULE_ID,
            "rule_version": RULE_VERSION,
            "decision": "rejected",
            "reason": "mis-classified",
            "analyst_id": "analyst-7",
            "deal_id": "01J0DEAL000000000000000001",
            "new_rule_version": None,
            "ts": "2026-06-29T00:00:00+00:00",
        }
    )
    assert req.rule_id == RULE_ID
    assert req.rule_version == RULE_VERSION
    assert req.decision == "rejected"
    assert req.analyst_id == "analyst-7"
    assert req.deal_id == "01J0DEAL000000000000000001"


def test_redis_consumer_drains_stream_and_stages_pending_version() -> None:
    runner = _seeded_runner()
    fake = FakeRedis()
    # Publish a rejected feedback the way AGENTS_08's FeedbackPipeline does.
    _publish_feedback(
        fake,
        {
            "event": "feedback.received",
            "rule_id": RULE_ID,
            "rule_version": RULE_VERSION,
            "decision": "rejected",
            "reason": "Mis-classified a recurring restructuring charge.",
            "analyst_id": "analyst-7",
            "deal_id": "01J0DEAL000000000000000001",
            "new_rule_version": None,
            "ts": "2026-06-29T00:00:00+00:00",
        },
    )

    consumer = RedisFeedbackConsumer(runner, redis_url="redis://fake:6379/0")
    # Swap the lazily-built client for the fake so no real Redis is touched.
    consumer._client = fake  # type: ignore[attr-defined]
    consumer._group_ready = True  # skip xgroup_create (FakeRedis supports it but be explicit)

    staged = consumer.poll_once()
    assert staged == 1
    # The message was acked so a second poll is a no-op.
    assert consumer.poll_once() == 0

    # A new pending rule version was staged (DRAFT), active release untouched.
    feedback = runner.store.list_feedback(rule_id=RULE_ID)
    assert len(feedback) == 1
    record = feedback[0]
    assert record.decision == "rejected"
    assert record.new_rule_version is not None
    staged_rule = runner.store.get_rule(RULE_ID, record.new_rule_version)
    assert staged_rule is not None
    from fany_rules.rule import RuleStatus

    assert staged_rule.status is RuleStatus.DRAFT


def test_redis_consumer_acks_poisoned_row_and_keeps_draining() -> None:
    runner = _seeded_runner()
    fake = FakeRedis()
    # A malformed payload (missing rule_id) must not crash the loop.
    _publish_feedback(fake, {"event": "feedback.received"})
    _publish_feedback(
        fake,
        {
            "event": "feedback.received",
            "rule_id": RULE_ID,
            "rule_version": RULE_VERSION,
            "decision": "rejected",
            "reason": "ok",
            "analyst_id": "analyst-7",
            "deal_id": "01J0DEAL000000000000000001",
            "new_rule_version": None,
            "ts": "2026-06-29T00:00:00+00:00",
        },
    )

    consumer = RedisFeedbackConsumer(runner, redis_url="redis://fake:6379/0")
    consumer._client = fake  # type: ignore[attr-defined]
    consumer._group_ready = True  # type: ignore[attr-defined]

    staged = consumer.poll_once()
    # The poisoned row is acked and skipped; the good row stages one version.
    assert staged == 1
    assert len(runner.store.list_feedback(rule_id=RULE_ID)) == 1
