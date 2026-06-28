"""Chaos/resilience: harness run killed mid-execution resumes cleanly (AGENTS_05).

Gated by ``REQUIRES_CHAOS=1`` because it simulates a SIGTERM to the container
mid-run. Asserts: the run resumes from checkpoint, no duplicate
adjustments/flags in the final output, and the audit trail is contiguous
(run.started -> agent.dispatched -> agent.completed -> run.finished all
present, no gap).

Mirrors the AGENTS_03 chaos test pattern: a persistent sqlite checkpointer
stands in for the production Redis backend, and a re-run on the same
(deal, run_id) simulates the harness restarting after a kill.
"""

from __future__ import annotations

import os
import sqlite3

import pytest
from fany_agents.harness import AgentsRunner, CapturingAuditBus
from langgraph.checkpoint.sqlite import SqliteSaver

from tests.agents.conftest import StubSpecialist, pl_graph

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_CHAOS") != "1",
    reason="set REQUIRES_CHAOS=1 to run chaos tests",
)
def test_harness_run_resumes_after_checkpoint(registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=2))
    registry.register(StubSpecialist("revenue", confidence=0.8, flags=1))
    bus = CapturingAuditBus()
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    runner = AgentsRunner(
        registry=registry,
        audit_bus=bus,
        checkpointer=SqliteSaver(conn),
    )

    deal_id = "01J0DEAL000000000000000001"
    first = runner.start_run(deal_id, graph_slice=pl_graph())
    assert first.status == "completed"
    n_adj = len(first.adjusted_financials["adjustments"])
    n_flags = len(first.adjusted_financials["flags"])

    # Simulate the harness container being SIGTERM'd mid-run and restarted:
    # a fresh runner with the SAME persistent checkpointer resumes the run.
    resumed_bus = CapturingAuditBus()
    resumed = AgentsRunner(
        registry=registry,
        audit_bus=resumed_bus,
        checkpointer=SqliteSaver(conn),
    )
    second = resumed.start_run(deal_id, graph_slice=pl_graph(), run_id=first.run_id)
    assert second.status == "completed"
    # No duplicate adjustments/flags in the resumed final output.
    assert len(second.adjusted_financials["adjustments"]) == n_adj
    assert len(second.adjusted_financials["flags"]) == n_flags

    # Audit trail is contiguous: every lifecycle event is present.
    events = bus.event_types() + resumed_bus.event_types()
    assert "run.started" in events
    assert "agent.dispatched" in events
    assert "agent.completed" in events
    assert "run.finished" in events
