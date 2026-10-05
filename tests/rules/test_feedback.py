"""Feedback: rejected feedback -> new version, active release unchanged (AGENTS_04)."""

from __future__ import annotations

import pytest
from fany_rules.rule import FeedbackRequest, RuleStatus


def test_rejected_feedback_stages_new_version(runner, active_store) -> None:
    rule_id = "cfi.expense.add_back.one_off"
    rule_version = "1.1.0"
    before = active_store.current_release()
    assert before is not None
    assert before.active

    record = runner.record_feedback(
        FeedbackRequest(
            rule_id=rule_id,
            rule_version=rule_version,
            decision="rejected",
            reason="Mis-classified a recurring restructuring charge.",
            analyst_id="analyst-7",
            deal_id="01J0DEAL000000000000000001",
        )
    )
    assert record.decision == "rejected"
    assert record.new_rule_version is not None
    # The staged version is DRAFT and is a bumped patch of the original.
    staged = active_store.get_rule(rule_id, record.new_rule_version)
    assert staged is not None
    assert staged.status is RuleStatus.DRAFT
    assert staged.version != rule_version

    # The active release is unchanged: same version label, still active, and
    # the original rule version is still the one in the release.
    after = active_store.current_release()
    assert after is not None
    assert after.version == before.version
    assert after.active
    assert (rule_id, rule_version) in after.rule_keys
    assert (rule_id, record.new_rule_version) not in after.rule_keys


def test_confirmed_feedback_does_not_stage(runner, active_store) -> None:
    rule_id = "cfi.revenue.related_party_concentration"
    rule_version = "1.1.0"
    record = runner.record_feedback(
        FeedbackRequest(
            rule_id=rule_id,
            rule_version=rule_version,
            decision="confirmed",
            reason="Correctly flagged a 25% related-party concentration.",
            analyst_id="analyst-3",
            deal_id="01J0DEAL000000000000000002",
        )
    )
    assert record.decision == "confirmed"
    assert record.new_rule_version is None
    # No new rule version was staged.
    assert active_store.latest_version(rule_id) == rule_version


def test_modified_feedback_stages_with_modified_condition(runner, active_store) -> None:
    rule_id = "cfi.expense.add_back.restructuring"
    rule_version = "1.1.0"
    new_condition = {
        "op": "and",
        "args": [
            {"op": "line_item.matches_canonical", "canonical": ["RestructuringExpense"]},
            {"op": "line_item.reported_label_contains", "needle": "restructuring"},
        ],
    }
    record = runner.record_feedback(
        FeedbackRequest(
            rule_id=rule_id,
            rule_version=rule_version,
            decision="modified",
            reason="Tightened condition to only RestructuringExpense.",
            analyst_id="analyst-9",
            deal_id="01J0DEAL000000000000000003",
            modified_condition=new_condition,
        )
    )
    assert record.new_rule_version is not None
    staged = active_store.get_rule(rule_id, record.new_rule_version)
    assert staged is not None
    assert staged.status is RuleStatus.DRAFT
    assert staged.condition == new_condition


def test_feedback_on_unknown_rule_rejected(runner) -> None:
    with pytest.raises(ValueError, match="unknown rule"):
        runner.record_feedback(
            FeedbackRequest(
                rule_id="cfi.does_not.exist",
                rule_version="1.1.0",
                decision="rejected",
                reason="no such rule",
                analyst_id="analyst-1",
            )
        )
