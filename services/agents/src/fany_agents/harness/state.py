"""Run state + run store for the agent harness (AGENTS_05).

The ``Run`` abstraction: ``POST /agents/run?deal_id=...`` starts a pipeline;
``GET /agents/runs/{id}`` returns state. State is per-deal, persisted, and
resumable: a killed run resumes from the last LangGraph checkpoint without
re-dispatching specialists that already produced an ``AgentResult``.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger("fany_agents.harness")


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class RunState:
    """Per-run state persisted + resumable across harness restarts."""

    run_id: str
    deal_id: str
    status: str = "planning"  # planning|dispatching|collecting|finalising|completed|partial|interrupted|failed
    started_at: str = field(default_factory=_now)
    finished_at: str | None = None
    graph_slice: dict[str, Any] = field(default_factory=dict)
    rule_adjustments: list[dict[str, Any]] = field(default_factory=list)
    rule_flags: list[dict[str, Any]] = field(default_factory=list)
    plan: dict[str, Any] = field(default_factory=dict)
    dispatched: list[str] = field(default_factory=list)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    failed_agents: list[str] = field(default_factory=list)
    adjusted_financials: dict[str, Any] | None = None
    confidence: float | None = None
    transitions: list[dict[str, Any]] = field(default_factory=list)

    def record_transition(self, event: str, **extra: Any) -> dict[str, Any]:
        transition = {"event": event, "ts": _now(), **extra}
        self.transitions.append(transition)
        return transition

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "deal_id": self.deal_id,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "dispatched": list(self.dispatched),
            "failed_agents": list(self.failed_agents),
            "results_count": len(self.results),
            "adjusted_financials": self.adjusted_financials,
            "confidence": self.confidence,
            "transitions": list(self.transitions),
        }


class RunStore:
    """In-memory registry of agent runs.

    Thread-safe so concurrent ``POST /agents/run`` calls (and a background
    worker) can update runs without races. The LangGraph checkpointer holds the
    router graph state; this store holds the ``RunState`` envelope the HTTP
    API returns. A future iteration can persist this to postgres; the contract
    is the :class:`RunState` dict returned by :meth:`get`.
    """

    def __init__(self) -> None:
        self._runs: dict[str, RunState] = {}
        self._lock = threading.RLock()

    def create(self, run_id: str, deal_id: str) -> RunState:
        with self._lock:
            state = RunState(run_id=run_id, deal_id=deal_id)
            self._runs[run_id] = state
            return state

    def get(self, run_id: str) -> RunState | None:
        with self._lock:
            return self._runs.get(run_id)

    def all_runs(self) -> list[RunState]:
        with self._lock:
            return list(self._runs.values())

    def update(self, run_id: str, **fields: Any) -> RunState | None:
        with self._lock:
            state = self._runs.get(run_id)
            if state is None:
                return None
            for key, value in fields.items():
                if hasattr(state, key):
                    setattr(state, key, value)
            return state

    def finish(self, run_id: str, status: str) -> RunState | None:
        return self.update(run_id, status=status, finished_at=_now())


_default_store: RunStore | None = None


def get_run_store() -> RunStore:
    global _default_store
    if _default_store is None:
        _default_store = RunStore()
    return _default_store


__all__ = ["RunState", "RunStore", "get_run_store"]
