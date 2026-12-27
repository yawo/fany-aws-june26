"""DD §13 finding-quality rubric: earned scores over SYNTHETIC fixtures.

Every implemented workstream x {positive, conflicting, missing-evidence},
0-2 on six dimensions, two independent deterministic scoring passes
(object vs serialized/report). This is not human double review — that
checklist item stays unticked; see rubric.py and
docs/diligence_evaluation.md.
"""

from __future__ import annotations

import json

from fany_agents.diligence.catalog import CATALOG
from fany_config.diligence import WorkstreamId

from tests.diligence.evaluation.rubric import (
    CONDITIONS,
    CRITICAL_DIMENSIONS,
    DIMENSIONS,
    RESULTS_PATH,
    evaluate_all,
)


def test_rubric_sample_covers_every_workstream_and_condition() -> None:
    results = evaluate_all()
    assert {c["workstream"] for c in results["cases"]} == {ws.value for ws in WorkstreamId}
    assert {ws.value for ws in CATALOG} == {ws.value for ws in WorkstreamId}
    for ws in WorkstreamId:
        conditions = {c["condition"] for c in results["cases"] if c["workstream"] == ws.value}
        assert conditions == set(CONDITIONS), ws
    assert results["synthetic"] is True
    for case in results["cases"]:
        assert case["evidence_note"]
        assert set(case["rationale"]) == set(DIMENSIONS)


def test_rubric_no_critical_zero_and_mean_at_least_10_per_workstream() -> None:
    results = evaluate_all()
    for case in results["cases"]:
        for scorer in ("scores_scorer_a", "scores_scorer_b"):
            for dim in CRITICAL_DIMENSIONS:
                assert case[scorer][dim] > 0, (case["case"], scorer, dim)
            assert all(0 <= score <= 2 for score in case[scorer].values())
    for ws, summary in results["workstreams"].items():
        assert summary["mean_total_scorer_a"] >= 10, ws
        assert summary["mean_total_scorer_b"] >= 10, ws


def test_rubric_two_scoring_passes_agree() -> None:
    results = evaluate_all()
    assert results["disagreements"] == []
    for case in results["cases"]:
        assert case["scores_scorer_a"] == case["scores_scorer_b"], case["case"]


def test_rubric_results_file_matches_computed_scores() -> None:
    """Committed results are preserved by workflow version; drift fails."""
    committed = json.loads(RESULTS_PATH.read_text())
    assert committed == evaluate_all()
    assert committed["workflow_version"] == "dd-0.1"
    assert committed["fixture_version"] == "synthetic-v1"
