"""AGENTS_29.1 — per-org usage rollup over the version log."""

from __future__ import annotations

from datetime import UTC, datetime

from fany_agents.versions import VersionStore
from fany_config import AnalysisVersion

RID = "01J0RUN0000000000000000A1"


def test_rollup_counts_runs_by_mode_and_scopes_to_deal_ids() -> None:
    store = VersionStore()
    store.record(
        "d1", run_id=RID, document_set_hash="h", adjusted_financials=None, mode="screening"
    )
    store.record("d1", run_id=RID, document_set_hash="h", adjusted_financials=None, mode="full")
    store.record("d2", run_id=RID, document_set_hash="h", adjusted_financials=None, mode="full")
    store.record("d3", run_id=RID, document_set_hash="h", adjusted_financials=None, mode="full")

    rollup = store.usage_rollup(["d1", "d2"])  # d3 belongs to another org

    assert rollup["deals"] == 2
    assert rollup["runs"] == 3
    assert rollup["screening_runs"] == 1
    assert rollup["full_runs"] == 2


def test_rollup_buckets_runs_by_quarter() -> None:
    store = VersionStore()

    def _v(version: int, created_at: str) -> AnalysisVersion:
        return AnalysisVersion(
            deal_id="d1",
            version=version,
            run_id=RID,
            document_set_hash="h",
            created_at=created_at,
            mode="full",
        )

    # now = Q3 2026 (Jul–Sep). One run this quarter, one last (Q2), one older (Q1).
    store._by_deal["d1"] = [
        _v(1, "2026-01-15T00:00:00+00:00"),  # Q1 — neither bucket
        _v(2, "2026-05-01T00:00:00+00:00"),  # Q2 — previous quarter
        _v(3, "2026-08-01T00:00:00+00:00"),  # Q3 — this quarter
    ]
    now = datetime(2026, 7, 8, tzinfo=UTC)

    rollup = store.usage_rollup(["d1"], now=now)

    assert rollup["runs"] == 3
    assert rollup["runs_this_quarter"] == 1
    assert rollup["runs_prev_quarter"] == 1
    assert rollup["qoq_delta"] == 0


def test_rollup_empty_for_unknown_deals() -> None:
    store = VersionStore()
    store.record("d1", run_id=RID, document_set_hash="h", adjusted_financials=None)
    assert store.usage_rollup(["other"])["deals"] == 0
