from __future__ import annotations

import re

from fany_obs import LLMCostTracker
from fany_obs.llm_tracker import _gauge


def test_record_and_get_spend_in_memory() -> None:
    tracker = LLMCostTracker()  # no engine -> in-memory
    tracker.record("fast_extract", input_tokens=100, output_tokens=50)
    tracker.record("fast_extract", input_tokens=200, output_tokens=0)
    tracker.record("judgment", input_tokens=10, output_tokens=5)
    spend = tracker.get_spend_by_category()
    # fast_extract uses default rate card 0.00015/0.0006
    expected_fast = (300 / 1000) * 0.00015 + (50 / 1000) * 0.0006
    assert abs(spend["fast_extract"] - expected_fast) < 1e-12
    assert spend["judgment"] > 0
    assert spend["critical_flag"] == 0.0


def test_models_by_category_scopes_to_run_and_deal() -> None:
    tracker = LLMCostTracker()
    tracker.record(
        "fast_extract",
        input_tokens=10,
        output_tokens=5,
        model="fast-2",
        run_id="r1",
        deal_id="d1",
    )
    tracker.record(
        "judgment",
        input_tokens=10,
        output_tokens=5,
        model="judge-1",
        run_id="r1",
        deal_id="d1",
    )
    tracker.record(
        "judgment",
        input_tokens=10,
        output_tokens=5,
        model="other-run-model",
        run_id="r2",
        deal_id="d2",
    )
    # scoped to run r1: only its two models, keyed by category
    assert tracker.models_by_category(run_id="r1") == {
        "fast_extract": "fast-2",
        "judgment": "judge-1",
    }
    # scoping by deal works too, and never leaks r2's model
    assert tracker.models_by_category(deal_id="d1") == {
        "fast_extract": "fast-2",
        "judgment": "judge-1",
    }
    assert tracker.models_by_category(run_id="r2") == {"judgment": "other-run-model"}
    # calls with no model recorded are skipped
    tracker.record("critical_flag", input_tokens=1, output_tokens=1, run_id="r3")
    assert tracker.models_by_category(run_id="r3") == {}


def test_record_unknown_category_raises() -> None:
    tracker = LLMCostTracker()
    import pytest

    with pytest.raises(ValueError):
        tracker.record("bogus", input_tokens=1, output_tokens=1)


def test_prometheus_metric_appears_in_metrics_output() -> None:
    # Reset the gauge labels so the test is deterministic.
    try:
        _gauge().clear()
    except Exception:
        pass
    tracker = LLMCostTracker()
    tracker.record("critical_flag", input_tokens=1000, output_tokens=500)
    out = tracker.metrics().decode()
    assert "fany_llm_spend_dollars_total" in out
    assert 'category="critical_flag"' in out
    # Sanity: metric value is a number
    assert re.search(r'fany_llm_spend_dollars_total\{category="critical_flag"\} \d', out)


def test_persists_to_sqlite(tmp_path) -> None:
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{tmp_path / 'spend.db'}")
    tracker = LLMCostTracker(engine=engine)
    tracker.record("judgment", input_tokens=100, output_tokens=20, model="judgment-mock")
    tracker.record("judgment", input_tokens=50, output_tokens=10, model="judgment-mock")
    spend = tracker.get_spend_by_category()
    expected = (150 / 1000) * 0.0015 + (30 / 1000) * 0.006
    assert abs(spend["judgment"] - expected) < 1e-12

    rows = list(tracker.rows())
    assert len(rows) == 2
    assert all(r["category"] == "judgment" for r in rows)
    assert all(r["model"] == "judgment-mock" for r in rows)
