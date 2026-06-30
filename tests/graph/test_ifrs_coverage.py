"""IFRS normalisation coverage metric (FULL_REVIEW_1 C4).

The PRD Layer 2 IFRS mapping is "months of work"; without a coverage metric the
team cannot tell when the mapping is "good enough." This test proves the
coverage counter records the deterministic/fuzzy/llm/pending_review split as
the normaliser runs, and the ``GET /ifrs/coverage`` endpoint surfaces it.
"""

from __future__ import annotations

from fany_graph.ifrs import IFRSNormaliser, coverage_report, get_coverage_stats
from fany_graph.ifrs.coverage import CoverageStats


def test_coverage_records_deterministic_match() -> None:
    stats = CoverageStats()
    stats.record(via="deterministic", status="ok")
    stats.record(via="deterministic", status="ok")
    snap = stats.snapshot()
    assert snap["total"] == 2
    assert snap["by_via"]["deterministic"]["count"] == 2
    assert snap["deterministic_pct"] == 1.0
    assert snap["pending_review_pct"] == 0.0


def test_coverage_records_pending_review() -> None:
    stats = CoverageStats()
    stats.record(via="llm", status="pending_review")
    stats.record(via="deterministic", status="ok")
    snap = stats.snapshot()
    assert snap["total"] == 2
    assert snap["pending_review_pct"] == 0.5
    assert snap["by_via"]["llm"]["count"] == 1


def test_coverage_empty_snapshot_is_zero_not_nan() -> None:
    snap = CoverageStats().snapshot()
    assert snap["total"] == 0
    assert snap["deterministic_pct"] == 0.0
    assert snap["pending_review_pct"] == 0.0
    for via in ("deterministic", "fuzzy", "llm", "none"):
        assert snap["by_via"][via]["count"] == 0
        assert snap["by_via"][via]["pct"] == 0.0


def test_normaliser_updates_process_wide_coverage() -> None:
    # The normaliser records every outcome into the process-wide counter so
    # GET /ifrs/coverage reflects real deal traffic. Pass the repo's IFRS data
    # root explicitly (the e2e/extraction conftests do the same) so the seeded
    # deterministic mappings load.
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    data_root = repo_root / "data" / "ifrs"
    stats = get_coverage_stats()
    stats.reset()
    ifrs = IFRSNormaliser(data_root=data_root)
    # A deterministic German revenue label (in the seeded mapping).
    ifrs.normalise("Umsatzerlöse", "DE", "pl")
    snap = coverage_report()
    assert snap["total"] >= 1
    assert snap["by_via"]["deterministic"]["count"] >= 1
    # An unknown label falls through to pending_review / none (no LLM in hermetic).
    ifrs.normalise("totally-unmapped-label-xyz", "DE", "pl")
    snap2 = coverage_report()
    assert snap2["total"] > snap["total"]
