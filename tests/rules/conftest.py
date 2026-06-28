"""Shared fixtures for rules-engine tests (AGENTS_04).

Hermetic: in-memory rule store + the repo's seeded CFI pack. No live postgres
or redis; the audit + feedback buses are NullAuditBus / NullFeedbackStream.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
from fany_rules.store import InMemoryRuleStore


@pytest.fixture
def cfi_pack_dir() -> Path:
    return default_data_root() / "cfi"


@pytest.fixture
def seeded_store(cfi_pack_dir: Path) -> InMemoryRuleStore:
    """A store pre-loaded with the CFI base pack (rules in DRAFT)."""
    store = InMemoryRuleStore()
    for rule in load_pack(cfi_pack_dir):
        store.upsert_rule(rule)
    return store


@pytest.fixture
def active_store(seeded_store: InMemoryRuleStore) -> InMemoryRuleStore:
    """A store with the CFI pack cut into active release v1.0.0."""
    keys = [r.key for r in seeded_store.list_rules()]
    seeded_store.create_release("1.0.0", keys, notes="CFI base release")
    seeded_store.activate_release("1.0.0")
    return seeded_store


@pytest.fixture
def runner(active_store: InMemoryRuleStore) -> RulesRunner:
    return RulesRunner(
        store=active_store,
        audit_bus=NullAuditBus(),
        feedback_stream=NullFeedbackStream(),
    )
