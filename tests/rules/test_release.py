"""Release lifecycle: create, switch active, rollback (AGENTS_04)."""

from __future__ import annotations

import pytest
from fany_rules.rule import RuleStatus
from fany_rules.store import InMemoryRuleStore


def _seed_two_versions(store: InMemoryRuleStore) -> None:
    from fany_rules.rule import Rule, RuleAction, RuleActionType, RuleSource

    base = Rule(
        id="cfi.expense.add_back.one_off",
        version="1.0.0",
        name="One-off expense add-back",
        ifrs_ref="IAS 1.99",
        condition={"op": "and", "args": [{"op": "constant", "value": True}]},
        action=RuleAction(type=RuleActionType.ADJUSTMENT, confidence_weight=0.9),
        rationale="baseline",
        source=RuleSource.CFI_BASE,
    )
    v2 = base.model_copy(update={"version": "1.0.1", "rationale": "tightened condition"})
    store.upsert_rule(base)
    store.upsert_rule(v2)


def test_create_release_activates_and_marks_rules(active_store) -> None:
    release = active_store.current_release()
    assert release is not None
    assert release.active
    assert release.version == "1.0.0"
    # Every rule in the release is ACTIVE; no DRAFT leak into the active set.
    active_rules = [r for r in active_store.list_rules(status=RuleStatus.ACTIVE)]
    assert active_rules
    assert all(r.status is RuleStatus.ACTIVE for r in active_rules)


def test_rollback_reactivates_prior_release(active_store) -> None:
    # Cut a second release that swaps one rule to a new version, then roll back.

    prior = active_store.current_release()
    assert prior is not None
    original_keys = list(prior.rule_keys)

    # Stage a v2 of the first rule and cut release 1.1.0 containing the v2.
    first_id, first_version = original_keys[0]
    v2 = active_store.get_rule(first_id, first_version).model_copy(
        update={"version": "9.0.0", "rationale": "v2"}
    )
    active_store.upsert_rule(v2)
    new_keys = [(first_id, "9.0.0")] + original_keys[1:]
    active_store.create_release("1.1.0", new_keys, notes="swap to v2")
    active_store.activate_release("1.1.0")

    current = active_store.current_release()
    assert current is not None
    assert current.version == "1.1.0"
    assert (first_id, "9.0.0") in current.rule_keys
    # Prior release is still retrievable and no longer active.
    prior_after = active_store.get_release("1.0.0")
    assert prior_after is not None
    assert not prior_after.active

    # Rollback: re-activate 1.0.0.
    rolled = active_store.activate_release("1.0.0")
    assert rolled.active
    assert active_store.current_release().version == "1.0.0"
    assert (first_id, first_version) in active_store.current_release().rule_keys


def test_create_release_rejects_unknown_rule(seeded_store) -> None:
    with pytest.raises(ValueError, match="unknown rule"):
        seeded_store.create_release("9.9.9", [("no.such.rule", "1.0.0")])


def test_create_release_rejects_duplicate_version(active_store) -> None:
    with pytest.raises(ValueError, match="already exists"):
        active_store.create_release("1.0.0", [])
