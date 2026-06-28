"""Integration: PostgresRuleStore mirrors InMemoryRuleStore (AGENTS_04).

Gated by REQUIRES_INFRA=1 because it needs the live postgres container (which
mounts ``infra/init/rules_schema.sql`` via the compose init volume). Mirrors the
audit service's infra-gated integration pattern: asserts the schema exists,
the full append-only CRUD surface works, and release activation flips the
active flag without deleting prior releases.
"""

from __future__ import annotations

import os

import pytest
from fany_config import get_settings
from fany_rules.rule import (
    Rule,
    RuleAction,
    RuleActionType,
    RuleSource,
    RuleStatus,
)
from fany_rules.store import PostgresRuleStore

pytestmark = pytest.mark.integration


def _rule(rule_id: str, version: str, rationale: str = "baseline") -> Rule:
    return Rule(
        id=rule_id,
        version=version,
        name=f"{rule_id} rule",
        ifrs_ref="IAS 1.99",
        condition={"op": "and", "args": [{"op": "constant", "value": True}]},
        action=RuleAction(type=RuleActionType.ADJUSTMENT, confidence_weight=0.9),
        rationale=rationale,
        source=RuleSource.CFI_BASE,
    )


@pytest.fixture
def store() -> PostgresRuleStore:
    settings = get_settings()
    store = PostgresRuleStore(dsn=settings.postgres_dsn)
    # Start each test from a clean slate so the append-only tables are
    # deterministic; the schema is append-only by version, not by row, so we
    # truncate before each test (this is a test-only convenience).
    conn = store._connect()  # noqa: SLF001
    with conn.cursor() as cur:
        cur.execute("TRUNCATE rule_feedback, rule_releases, rules")
        conn.commit()
    return store


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_rules_schema_is_present(store: PostgresRuleStore) -> None:
    """The compose init volume mounted rules_schema.sql; tables exist."""
    conn = store._connect()  # noqa: SLF001
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_name IN ('rules','rule_releases','rule_feedback') "
            "ORDER BY table_name"
        )
        names = [r[0] for r in cur.fetchall()]
    assert names == ["rule_feedback", "rule_releases", "rules"]


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_upsert_and_get_rule_round_trip(store: PostgresRuleStore) -> None:
    rule = _rule("cfi.integration.one", "1.0.0")
    store.upsert_rule(rule)
    fetched = store.get_rule("cfi.integration.one", "1.0.0")
    assert fetched is not None
    assert fetched.id == rule.id
    assert fetched.version == rule.version
    assert fetched.status is RuleStatus.DRAFT


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_list_rules_filters_by_status(store: PostgresRuleStore) -> None:
    store.upsert_rule(_rule("cfi.integration.two", "1.0.0"))
    assert len(store.list_rules(status=RuleStatus.DRAFT)) >= 1
    assert store.list_rules(status=RuleStatus.ACTIVE) == []


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_latest_version_picks_highest_semver(store: PostgresRuleStore) -> None:
    store.upsert_rule(_rule("cfi.integration.three", "1.0.0"))
    store.upsert_rule(_rule("cfi.integration.three", "1.0.2"))
    store.upsert_rule(_rule("cfi.integration.three", "1.0.1"))
    assert store.latest_version("cfi.integration.three") == "1.0.2"


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_release_lifecycle_marks_rules_and_preserves_prior(store: PostgresRuleStore) -> None:
    base = _rule("cfi.integration.four", "1.0.0")
    store.upsert_rule(base)
    store.create_release("1.0.0", [base.key], notes="first release")
    store.activate_release("1.0.0")
    active = store.current_release()
    assert active is not None
    assert active.version == "1.0.0"
    assert active.active
    rule = store.get_rule(base.id, base.version)
    assert rule is not None
    assert rule.status is RuleStatus.ACTIVE

    # Cut a second release with a bumped rule version; the prior release row
    # must remain (append-only) and flip to inactive.
    v2 = base.model_copy(update={"version": "1.0.1", "rationale": "tightened"})
    store.upsert_rule(v2)
    store.create_release("1.1.0", [v2.key], notes="second release")
    store.activate_release("1.1.0")
    current = store.current_release()
    assert current is not None
    assert current.version == "1.1.0"
    prior = store.get_release("1.0.0")
    assert prior is not None
    assert not prior.active

    # Rollback: re-activate 1.0.0.
    rolled = store.activate_release("1.0.0")
    assert rolled.active
    assert store.current_release().version == "1.0.0"


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_create_release_rejects_unknown_rule_and_duplicate_version(
    store: PostgresRuleStore,
) -> None:
    with pytest.raises(ValueError, match="unknown rule"):
        store.create_release("9.9.9", [("no.such.rule", "1.0.0")])
    rule = _rule("cfi.integration.five", "1.0.0")
    store.upsert_rule(rule)
    store.create_release("2.0.0", [rule.key])
    with pytest.raises(ValueError, match="already exists"):
        store.create_release("2.0.0", [rule.key])


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_record_feedback_stages_new_version_and_lists(store: PostgresRuleStore) -> None:
    rule = _rule("cfi.integration.six", "1.0.0")
    store.upsert_rule(rule)
    from fany_rules.rule import FeedbackRequest

    record = store.record_feedback(
        FeedbackRequest(
            rule_id=rule.id,
            rule_version=rule.version,
            decision="rejected",
            reason="Mis-classified a recurring restructuring charge.",
            analyst_id="analyst-7",
            deal_id="01J0DEAL000000000000000001",
        )
    )
    assert record.new_rule_version is not None
    staged = store.get_rule(rule.id, record.new_rule_version)
    assert staged is not None
    assert staged.status is RuleStatus.DRAFT
    listed = store.list_feedback(rule_id=rule.id)
    assert any(r.ulid == record.ulid for r in listed)
