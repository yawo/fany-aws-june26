"""Integration: PostgresRunStore mirrors RunStore (FULL_REVIEW_1 G1).

Gated by ``REQUIRES_INFRA=1`` because it needs the live postgres container
(which mounts ``infra/init/agents_schema.sql`` via the compose init volume).
Asserts the schema is present, a run survives a "restart" (a fresh store
instance re-hydrating from postgres), and the ``agent_runs`` payload column
holds the full ``RunState.to_dict()`` envelope.
"""

from __future__ import annotations

import os

import pytest
from fany_agents.harness.state import PostgresRunStore, RunStore

pytestmark = pytest.mark.integration


@pytest.fixture
def store() -> PostgresRunStore:
    from fany_config import get_settings

    settings = get_settings()
    store = PostgresRunStore(dsn=settings.postgres_dsn)
    conn = store._connect()
    with conn.cursor() as cur:
        cur.execute("TRUNCATE agent_runs")
        conn.commit()
    return store


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_agent_runs_schema_is_present(store: PostgresRunStore) -> None:
    conn = store._connect()
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM information_schema.tables WHERE table_name = 'agent_runs'")
        assert cur.fetchone() is not None


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_run_survives_restart(store: PostgresRunStore) -> None:
    state = store.create("01J0RUN0000000000000000AA", "01J0DEAL000000000000000001")
    state = store.update(
        state.run_id,
        status="completed",
        adjusted_financials={"deal_id": state.deal_id, "ebitda": 1_000_000.0},
        confidence=0.82,
    )
    store.finish(state.run_id, "completed")

    # Simulate a restart: a fresh store instance re-hydrates from postgres.
    from fany_config import get_settings

    settings = get_settings()
    restarted = PostgresRunStore(dsn=settings.postgres_dsn)
    rehydrated = restarted.get(state.run_id)
    assert rehydrated is not None
    assert rehydrated.run_id == state.run_id
    assert rehydrated.deal_id == state.deal_id
    assert rehydrated.status == "completed"
    assert rehydrated.confidence == 0.82
    assert rehydrated.adjusted_financials == {
        "deal_id": state.deal_id,
        "ebitda": 1_000_000.0,
    }

    # The listing surfaces the rehydrated run.
    all_runs = restarted.all_runs()
    assert any(r.run_id == state.run_id for r in all_runs)


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_run_store_contract_is_run_store(store: PostgresRunStore) -> None:
    # The postgres backend satisfies the same protocol as the in-memory store.
    assert isinstance(store, RunStore)


def test_get_run_store_defaults_to_in_memory_without_dsn() -> None:
    """FULL_REVIEW_1 G1: no DSN -> in-memory store (hermetic tests/dev)."""
    # Reset the cached default so the test is independent of other tests.
    import fany_agents.harness.state as state_mod
    from fany_agents.harness.state import RunStore, get_run_store

    orig = state_mod._default_store
    state_mod._default_store = None
    try:
        store = get_run_store(dsn=None)
        assert isinstance(store, RunStore)
        assert not isinstance(store, state_mod.PostgresRunStore)
    finally:
        state_mod._default_store = orig


def test_get_run_store_uses_postgres_when_dsn_set() -> None:
    """FULL_REVIEW_1 G1: a DSN -> PostgresRunStore (production)."""
    import fany_agents.harness.state as state_mod
    from fany_agents.harness.state import PostgresRunStore, get_run_store

    orig = state_mod._default_store
    state_mod._default_store = None
    try:
        store = get_run_store(dsn="postgresql://fany:pw@localhost:5432/fany")
        assert isinstance(store, PostgresRunStore)
    finally:
        state_mod._default_store = orig


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_finding_review_survives_restart(store: PostgresRunStore) -> None:
    """DD M5: review PATCH after restart persists (rehydrate-then-mutate)."""
    from fany_config import (
        DiligenceFinding,
        DiligenceResult,
        DiligenceSourceRef,
        FindingStatus,
        SourceKind,
    )

    deal_id = "01J0DEAL000000000000000001"
    run_id = "01J0RUN0000000000000000BB"
    finding = DiligenceFinding(
        deal_id=deal_id,
        run_id=run_id,
        title="add-back",
        rationale="generated",
        source_refs=[
            DiligenceSourceRef(
                kind=SourceKind.DOCUMENT,
                document_id="01J0DOC0000000000000000001",
                page=1,
            )
        ],
    )
    store.create(run_id, deal_id)
    store.update(
        run_id,
        status="completed",
        diligence_result=DiligenceResult(findings=[finding]).model_dump(mode="json"),
    )

    from fany_config import get_settings

    restarted = PostgresRunStore(dsn=get_settings().postgres_dsn)
    outcome = restarted.apply_diligence_review(
        deal_id=deal_id,
        run_id=run_id,
        finding_id=str(finding.id),
        status=FindingStatus.ACCEPTED,
        reviewer="user-1",
        reviewer_note="verified",
        note_provided=True,
    )
    assert outcome is not None
    reviewed, previous, changed = outcome
    assert changed is True and previous == "proposed"
    assert reviewed["status"] == "accepted"

    restarted2 = PostgresRunStore(dsn=get_settings().postgres_dsn)
    state = restarted2.get(run_id)
    assert state is not None and state.diligence_result is not None
    persisted = state.diligence_result["findings"][0]
    assert persisted["status"] == "accepted"
    assert persisted["reviewer"] == "user-1"
    assert persisted["reviewer_note"] == "verified"
