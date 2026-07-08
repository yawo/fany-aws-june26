"""Per-run cost attribution (AGENTS_28).

Without ``bind_run`` the cost tracker knows only *category*, so gross margin
per deal is unmeasurable. This proves an LLM call made inside a bound run is
tagged with run/deal/org/product, and the tracker aggregates by run/product.
"""

from __future__ import annotations

from fany_llm import bind_run, current_run_context
from fany_llm.cost import record_call, set_tracker
from fany_obs import LLMCostTracker


def _rows(tracker: LLMCostTracker) -> list[dict]:
    return list(tracker.rows())


def test_record_call_tags_spend_with_bound_run() -> None:
    tracker = LLMCostTracker()  # in-memory
    set_tracker(tracker)
    try:
        with bind_run(run_id="run-1", deal_id="deal-1", org_id="org-1", product="screening"):
            record_call(
                "fast_extract", input_tokens=100, output_tokens=20, latency_ms=5, model="m"
            )
        # A call outside a bound run records with null attribution (still logged).
        record_call("judgment", input_tokens=10, output_tokens=2, latency_ms=1, model="m")
    finally:
        set_tracker(None)

    rows = _rows(tracker)
    assert rows[0]["run_id"] == "run-1"
    assert rows[0]["deal_id"] == "deal-1"
    assert rows[0]["product"] == "screening"
    assert rows[1]["run_id"] is None

    assert set(tracker.cost_by_run()) == {"run-1"}
    assert tracker.cost_by_product()["screening"]["runs"] == 1.0
    assert tracker.spend_by_org()["org-1"] > 0.0


def test_context_resets_on_exit() -> None:
    assert current_run_context().run_id is None
    with bind_run(run_id="r"):
        assert current_run_context().run_id == "r"
    assert current_run_context().run_id is None
