"""Rejection reasons keep parser bugs out of the rules and the training set (REVIEW_OPUS_OCT H3)."""

from __future__ import annotations

import pytest
from fany_config import FeedbackDecision, FeedbackRequest, RejectionReason
from fany_rules.consumer import _to_feedback_request
from fany_rules.pack import default_data_root, load_pack
from fany_rules.rule import Adjustment
from fany_rules.rule import FeedbackRequest as RulesFeedback
from fany_rules.store import InMemoryRuleStore
from fany_rules.training import build_training_records
from pydantic import ValidationError

RULE = ("cfi.expense.add_back.one_off", "1.2.0")


def _store() -> InMemoryRuleStore:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    return store


def test_a_rejection_must_say_why() -> None:
    with pytest.raises(ValidationError, match="rejection_reason"):
        FeedbackRequest(
            target_ulid="T", decision=FeedbackDecision.REJECTED, reason="no", analyst_id="a"
        )


@pytest.mark.parametrize(
    ("reason", "stages"),
    [("extraction_error", False), ("judgment_disagreement", True)],
)
def test_only_a_judgment_disagreement_stages_a_rule_version(reason: str, stages: bool) -> None:
    store = _store()
    record = store.record_feedback(
        RulesFeedback(
            rule_id=RULE[0],
            rule_version=RULE[1],
            decision="rejected",
            reason="r",
            analyst_id="a",
            rejection_reason=reason,
        )
    )
    assert (record.new_rule_version is not None) is stages
    assert record.rejection_reason == reason


def test_consumer_carries_the_reason_from_the_stream() -> None:
    req = _to_feedback_request(
        {
            "rule_id": RULE[0],
            "rule_version": RULE[1],
            "decision": "rejected",
            "rejection_reason": RejectionReason.EXTRACTION_ERROR.value,
        }
    )
    assert not req.stages_new_version


def test_training_export_drops_extraction_error_rows() -> None:
    store = _store()
    rules = {r.key: r for r in store.list_rules()}
    adj = Adjustment(
        deal_id="D",
        line_item_ulid="L",
        rule_id=RULE[0],
        rule_version=RULE[1],
        delta_amount=1.0,
        rationale="r",
        confidence=0.9,
        ifrs_ref="IAS 1.99",
    )

    def export(reason: str) -> list[dict]:
        return build_training_records(
            rules_by_key=rules,
            graph_slice={"nodes": [], "edges": []},
            adjustments=[adj],
            flags=[],
            feedback={RULE: {"decision": "rejected", "rejection_reason": reason}},
            deal_id="D",
        )

    assert export("extraction_error") == []
    assert len(export("judgment_disagreement")) == 1
