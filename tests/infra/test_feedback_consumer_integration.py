"""Integration: ``feedback.received`` on Redis -> AGENTS_04 stages pending version.

FULL_REVIEW_1 E3 (rules side). Gated by ``REQUIRES_INFRA=1`` because it needs
the live Redis container. AGENTS_08's ``FeedbackPipeline`` publishes
``feedback.received`` to ``fany:feedback``; the rules ``RedisFeedbackConsumer``
drains that stream and calls ``RulesRunner.record_feedback`` so a new pending
rule version is staged — closing the PRD Moat 2 compounding loop in
production (not just in the in-memory ``CapturingFeedbackStream`` test).
"""

from __future__ import annotations

import json
import os

import pytest
from fany_config import get_settings
from fany_rules.consumer import FEEDBACK_STREAM, RedisFeedbackConsumer
from fany_rules.pack import default_data_root, load_pack
from fany_rules.rule import RuleStatus
from fany_rules.runner import RulesRunner
from fany_rules.store import InMemoryRuleStore

pytestmark = pytest.mark.integration

RULE_ID = "cfi.expense.add_back.one_off"
RULE_VERSION = "1.0.0"


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_feedback_received_on_redis_stages_pending_rule_version() -> None:
    import redis

    settings = get_settings()
    r = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    # Purge the stream so the test is deterministic.
    r.delete(FEEDBACK_STREAM)

    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    runner = RulesRunner(store=store)

    # Publish a rejected feedback the way AGENTS_08's FeedbackPipeline does.
    r.xadd(
        FEEDBACK_STREAM,
        {
            "event": json.dumps(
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
                sort_keys=True,
            )
        },
    )

    consumer = RedisFeedbackConsumer(runner, redis_url=settings.redis_url)
    staged = consumer.poll_once()
    assert staged == 1

    feedback = runner.store.list_feedback(rule_id=RULE_ID)
    assert len(feedback) == 1
    record = feedback[0]
    assert record.new_rule_version is not None
    staged_rule = runner.store.get_rule(RULE_ID, record.new_rule_version)
    assert staged_rule is not None
    assert staged_rule.status is RuleStatus.DRAFT

    # The message was acked: a second poll drains nothing.
    assert consumer.poll_once() == 0
