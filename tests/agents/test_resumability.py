"""Resumability: kill mid-run -> restart -> completes, no duplicate adjustments (AGENTS_05).

AGENTS_05 success criterion: "State is resumable: restart harness mid-run ->
continues from checkpoint."

We simulate a kill by running the router once, then re-invoking it on the same
(deal, run) with the same LangGraph checkpointer. The dispatch node is
idempotent: specialists already present in ``results`` are skipped, so the
finalise node never double-counts adjustments/flags.
"""

from __future__ import annotations

import sqlite3

from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.router import InMemorySpecialistRegistry, RouterGraph
from langgraph.checkpoint.sqlite import SqliteSaver

from tests.agents.conftest import StubSpecialist, pl_graph


def _runner_with_persistent_checkpoint(
    conn: sqlite3.Connection, registry: InMemorySpecialistRegistry, bus: CapturingAuditBus
) -> AgentsRunner:
    return AgentsRunner(
        registry=registry,
        audit_bus=bus,
        checkpointer=SqliteSaver(conn),
    )


def test_rerun_does_not_duplicate_adjustments(registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=2))
    registry.register(StubSpecialist("revenue", confidence=0.8, flags=1))
    bus = CapturingAuditBus()
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    runner = _runner_with_persistent_checkpoint(conn, registry, bus)

    deal_id = "01J0DEAL000000000000000001"
    first = runner.start_run(deal_id, graph_slice=pl_graph())
    assert first.status == "completed"
    n_adj_first = len(first.adjusted_financials["adjustments"])
    n_flags_first = len(first.adjusted_financials["flags"])
    assert n_adj_first == 2
    assert n_flags_first == 1

    # Simulate a resume: a second run for the SAME (deal, run_id) reuses the
    # LangGraph checkpoint. Dispatch skips specialists already in `results`,
    # so the finalise node does not double-count.
    runner2 = _runner_with_persistent_checkpoint(conn, registry, CapturingAuditBus())
    # Re-run on the same run_id — the harness re-creates the RunState envelope
    # but the router's checkpointer restores prior state.
    second = runner2.start_run(deal_id, graph_slice=pl_graph(), run_id=first.run_id)
    assert second.status == "completed"
    n_adj_second = len(second.adjusted_financials["adjustments"])
    n_flags_second = len(second.adjusted_financials["flags"])
    assert n_adj_second == n_adj_first
    assert n_flags_second == n_flags_first
    # The confidence is stable across the resume.
    assert second.confidence == first.confidence


def test_router_dispatch_is_idempotent_on_resume(registry) -> None:
    """Directly exercise the router graph: re-invoking with the same checkpoint
    does not re-dispatch specialists that already produced an AgentResult."""
    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=1))
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    cp = SqliteSaver(conn)
    router = RouterGraph(registry=registry, checkpointer=cp)

    deal_id = "01J0DEAL000000000000000002"
    run_id = "01J0RUN0000000000000000001"
    graph = pl_graph()
    first = router.run(
        deal_id=deal_id,
        run_id=run_id,
        graph_slice=graph,
    )
    n_results_first = len(first.get("results", {}))
    n_adj_first = len(first["adjusted_financials"]["adjustments"])
    assert n_results_first == 2  # expense + revenue (skipped, not registered)

    # Re-invoke the same thread: plan returns the existing plan (no re-plan),
    # dispatch skips specialists already in results.
    second = router.run(
        deal_id=deal_id,
        run_id=run_id,
        graph_slice=graph,
    )
    assert len(second.get("results", {})) == n_results_first
    assert len(second["adjusted_financials"]["adjustments"]) == n_adj_first
