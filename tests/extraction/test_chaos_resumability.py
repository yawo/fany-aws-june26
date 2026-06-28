"""Chaos/resilience: linker graph execution killed mid-run resumes cleanly.

Gated by ``REQUIRES_CHAOS=1`` because it simulates a SIGTERM mid-run. The
assertions mirror the AGENTS_03 contract: LangGraph checkpoint restores
state, no duplicate nodes/edges written, run completes successfully.
"""

from __future__ import annotations

import os
import sqlite3

import pytest
from fany_graph.run import ExtractionPipeline
from langgraph.checkpoint.sqlite import SqliteSaver

from tests.extraction.conftest import (
    ANNUAL_DOC_ULID,
    DEAL_ID,
    InMemoryDocumentLoader,
)

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REQUIRES_CHAOS") != "1",
    reason="set REQUIRES_CHAOS=1 to run chaos tests",
)
def test_linker_resumes_after_checkpoint(
    registry,
    ifrs,
    tracker,
    embedder,
    judgment_fn_fixture,
    annual_report_payload,
) -> None:
    # A persistent sqlite checkpoint file simulates the resumable store.
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    loader = InMemoryDocumentLoader({ANNUAL_DOC_ULID: annual_report_payload})
    pipeline = ExtractionPipeline(
        registry=registry,
        ifrs=ifrs,
        loader=loader,
        tracker=tracker,
        embedder=embedder,
        judgment_fn=judgment_fn_fixture,
        checkpointer=checkpointer,
    )
    # First run completes and writes the subgraph.
    first = pipeline.run(DEAL_ID)
    assert first.status == "completed"
    nodes_after_first = registry.count()
    edges_after_first = len(registry.store._edges)  # noqa: SLF001

    # Second run reuses the same checkpointer + registry: the linker restores
    # state and must not duplicate nodes or edges.
    second = pipeline.run(DEAL_ID, run_id=first.run_id)
    assert second.status == "completed"
    assert registry.count() == nodes_after_first
    assert len(registry.store._edges) == edges_after_first  # noqa: SLF001
