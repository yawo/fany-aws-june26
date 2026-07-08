"""The harness records a run's real LLM model IDs into the audit trail (AGENTS_30).

Audit rows carry component *versions*, not model strings; the EU AI Act
disclosure annex wants the literal models. The runner reads them from the cost
tracker post-run and emits one canonical ``agent.completed`` event carrying
``extra.models_by_category`` — no-op when cost tracking is off.
"""

from __future__ import annotations

import fany_llm
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_obs import LLMCostTracker


def test_emit_models_used_records_real_models() -> None:
    bus = CapturingAuditBus()
    runner = AgentsRunner(audit_bus=bus)
    tracker = LLMCostTracker()  # in-memory
    tracker.record("judgment", input_tokens=10, output_tokens=5, model="judge-1", run_id="r1")
    tracker.record("fast_extract", input_tokens=10, output_tokens=5, model="fast-2", run_id="r1")
    fany_llm.set_tracker(tracker)
    try:
        runner._emit_models_used(run_id="r1", deal_id="d1")
    finally:
        fany_llm.set_tracker(None)

    events = [e for e in bus.events if e.get("event") == "agent.completed"]
    assert len(events) == 1
    extra = events[0]["extra"]
    assert extra["run_id"] == "r1"
    assert extra["models_by_category"] == {"judgment": "judge-1", "fast_extract": "fast-2"}
    assert events[0]["deal_id"] == "d1"


def test_emit_models_used_noop_without_tracker() -> None:
    bus = CapturingAuditBus()
    runner = AgentsRunner(audit_bus=bus)
    fany_llm.set_tracker(None)
    runner._emit_models_used(run_id="r1", deal_id="d1")
    assert bus.events == []
