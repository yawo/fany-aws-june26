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
    # DD M2: immutable diligence request snapshot + generated result.
    # Persisted via to_dict() (single source of truth: agent_runs.payload);
    # absent/None on legacy runs so their payload shape is unchanged.
    diligence_request: dict[str, Any] | None = None
    diligence_result: dict[str, Any] | None = None
    # Failure reason, persisted in the payload: a failed/interrupted run must
    # never be silent about why (live demo run failed with dispatched=[] and
    # no error anywhere in the payload).
    error: str | None = None
    transitions: list[dict[str, Any]] = field(default_factory=list)

    def record_transition(self, event: str, **extra: Any) -> dict[str, Any]:
        transition = {"event": event, "ts": _now(), **extra}
        self.transitions.append(transition)
        return transition

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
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
            "error": self.error,
            "transitions": list(self.transitions),
        }
        if self.diligence_request is not None:
            payload["diligence_request"] = self.diligence_request
        if self.diligence_result is not None:
            payload["diligence_result"] = self.diligence_result
        return payload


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

    def apply_diligence_review(
        self,
        *,
        deal_id: str,
        run_id: str,
        finding_id: str,
        status: Any,
        reviewer: str,
        reviewer_note: str | None = None,
        note_provided: bool = False,
    ) -> tuple[dict[str, Any], str, bool] | None:
        """Atomically apply a finding review (DD M5).

        Returns ``(finding, previous_status, changed)`` or ``None`` when the
        run does not exist / belongs to another deal. Raises
        ``FindingNotFoundError``/``ValueError`` from the review logic.
        The read-modify-write happens under the store lock so concurrent
        reviewers cannot lose each other's decisions.
        """
        from fany_agents.diligence.review import apply_finding_review

        with self._lock:
            state = self._runs.get(run_id)
            if state is None or state.deal_id != deal_id:
                return None
            payload, finding, previous, changed = apply_finding_review(
                state.diligence_result,
                deal_id=deal_id,
                run_id=run_id,
                finding_id=finding_id,
                status=status,
                reviewer=reviewer,
                reviewer_note=reviewer_note,
                note_provided=note_provided,
            )
            if changed:
                state.diligence_result = payload
            return finding, previous, changed


class PostgresRunStore(RunStore):
    """Production run store backed by postgres (FULL_REVIEW_1 G1).

    Mirrors :class:`fany_rules.store.PostgresRuleStore` /
    :class:`fany_audit.store.PostgresAuditStore`: the in-memory ``RunStore``
    contract is unchanged, but every create/update/finish persists to the
    ``agent_runs`` table (schema in ``infra/init/agents_schema.sql``) so a
    container restart does not lose the run list + adjusted_financials
    payload. Constructed lazily from the DSN so the service boots without a
    live postgres (the API falls back to the in-memory store in dev).

    The ``payload`` column holds the full ``RunState.to_dict()`` JSON so the
    HTTP contract is the row (GET /agents/runs/{id} returns the persisted
    payload; GET /agents/runs lists the denormalised status index).
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        super().__init__()
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def _persist(self, state: RunState) -> None:  # pragma: no cover - integration only
        import json

        conn = self._connect()
        payload = json.dumps(state.to_dict(), sort_keys=True, default=str)
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO agent_runs (run_id, deal_id, status, started_at,
                                           finished_at, confidence, payload)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (run_id) DO UPDATE SET
                       status = EXCLUDED.status,
                       finished_at = EXCLUDED.finished_at,
                       confidence = EXCLUDED.confidence,
                       payload = EXCLUDED.payload""",
                (
                    state.run_id,
                    state.deal_id,
                    state.status,
                    state.started_at,
                    state.finished_at,
                    state.confidence,
                    payload,
                ),
            )
            conn.commit()

    def create(self, run_id: str, deal_id: str) -> RunState:  # pragma: no cover
        state = super().create(run_id, deal_id)
        self._persist(state)
        return state

    def get(self, run_id: str) -> RunState | None:  # pragma: no cover - integration only
        in_memory = super().get(run_id)
        if in_memory is not None:
            return in_memory
        # Fall back to the persisted row (a restart re-hydrates the envelope).
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT payload FROM agent_runs WHERE run_id = %s", (run_id,))
            row = cur.fetchone()
        if row is None:
            return None
        payload = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        state = _run_state_from_payload(payload)
        # DD M5: cache the rehydrated envelope so update()/review after a
        # restart mutate (and persist) the real run instead of no-oping.
        with self._lock:
            self._runs[run_id] = state
        return state

    def all_runs(self) -> list[RunState]:  # pragma: no cover - integration only
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT payload FROM agent_runs ORDER BY started_at DESC LIMIT 500")
            rows = cur.fetchall()
        return [
            _run_state_from_payload(json.loads(r[0]) if isinstance(r[0], str) else r[0])
            for r in rows
        ]

    def update(self, run_id: str, **fields: Any) -> RunState | None:  # pragma: no cover
        state = super().update(run_id, **fields)
        if state is None:
            # Restart path: load + cache from postgres, then apply.
            if self.get(run_id) is not None:
                state = super().update(run_id, **fields)
        if state is not None:
            self._persist(state)
        return state

    def apply_diligence_review(  # pragma: no cover - integration only
        self,
        *,
        deal_id: str,
        run_id: str,
        finding_id: str,
        status: Any,
        reviewer: str,
        reviewer_note: str | None = None,
        note_provided: bool = False,
    ) -> tuple[dict[str, Any], str, bool] | None:
        """Postgres read-modify-write under SELECT ... FOR UPDATE (DD M5).

        The row lock serialises concurrent reviewers across replicas; the
        in-memory cache is refreshed from the committed payload.
        """
        import json

        from fany_agents.diligence.review import apply_finding_review

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("BEGIN")
            try:
                cur.execute(
                    "SELECT payload FROM agent_runs "
                    "WHERE run_id = %s AND deal_id = %s FOR UPDATE",
                    (run_id, deal_id),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute("ROLLBACK")
                    return None
                payload = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                state = _run_state_from_payload(payload)
                new_payload, finding, previous, changed = apply_finding_review(
                    state.diligence_result,
                    deal_id=deal_id,
                    run_id=run_id,
                    finding_id=finding_id,
                    status=status,
                    reviewer=reviewer,
                    reviewer_note=reviewer_note,
                    note_provided=note_provided,
                )
                if changed:
                    state.diligence_result = new_payload
                    cur.execute(
                        "UPDATE agent_runs SET payload = %s WHERE run_id = %s",
                        (json.dumps(state.to_dict(), sort_keys=True, default=str), run_id),
                    )
                cur.execute("COMMIT")
            except Exception:
                cur.execute("ROLLBACK")
                raise
        with self._lock:
            self._runs[run_id] = state
        return finding, previous, changed


def _run_state_from_payload(payload: dict[str, Any]) -> RunState:
    """Re-hydrate a ``RunState`` from a persisted ``to_dict()`` payload."""
    state = RunState(
        run_id=payload["run_id"],
        deal_id=payload["deal_id"],
        status=payload.get("status", "planning"),
        started_at=payload.get("started_at", _now()),
        finished_at=payload.get("finished_at"),
        adjusted_financials=payload.get("adjusted_financials"),
        confidence=payload.get("confidence"),
        diligence_request=payload.get("diligence_request"),
        diligence_result=payload.get("diligence_result"),
        error=payload.get("error"),
    )
    for t in payload.get("transitions", []):
        state.transitions.append(dict(t))
    for d in payload.get("dispatched", []):
        state.dispatched.append(d)
    for f in payload.get("failed_agents", []):
        state.failed_agents.append(f)
    return state


_default_store: RunStore | None = None


def get_run_store(dsn: str | None = None) -> RunStore:
    """Return the process-wide run store.

    FULL_REVIEW_1 G1: when ``dsn`` is set (production, ``AGENTS_DATABASE_URL``
    or the shared ``POSTGRES_DSN``), return a :class:`PostgresRunStore` so runs
    survive restarts. Otherwise return the in-memory store (hermetic tests +
    dev). The first call wins; subsequent calls return the cached store.
    """
    global _default_store
    if _default_store is None:
        if dsn:
            _default_store = PostgresRunStore(dsn)
        else:
            _default_store = RunStore()
    return _default_store


__all__ = ["PostgresRunStore", "RunState", "RunStore", "get_run_store"]
