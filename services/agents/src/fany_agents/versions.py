"""Analysis version store + pipeline progress tracker (AGENTS_23).

Two living-deal concerns owned here:

- **Snapshot versioning.** Every completed run records an append-only
  :class:`AnalysisVersion` for its deal (auto-incrementing n, parent = the prior
  version). Two versions diff into the delta memo.
- **Progress.** Per-run stage events (ingested → extracted → linked → agent x/5
  → outputs) so the portal renders a live stage tracker and surfaces
  **preliminary flags** the moment the first specialist completes — a partial
  answer at minute 30 is how Fany feels fast even when the full pack takes 24h.

# ponytail: in-memory; the append-only version log maps straight onto a
# Postgres table (deal_id, version) when durability matters.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

from fany_config import AnalysisVersion


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _quarter_index(iso: str) -> int | None:
    """Absolute quarter number (year*4 + q) for an ISO timestamp, or None."""
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return dt.year * 4 + (dt.month - 1) // 3


class VersionStore:
    """Append-only per-deal analysis version log."""

    def __init__(self) -> None:
        self._by_deal: dict[str, list[AnalysisVersion]] = {}
        self._lock = threading.RLock()

    def record(
        self,
        deal_id: str,
        *,
        run_id: str,
        document_set_hash: str,
        adjusted_financials: dict[str, Any] | None,
        status: str = "completed",
        mode: str = "full",
        sector: str | None = None,
        size_band: str | None = None,
        document_type_hashes: dict[str, str] | None = None,
        diligence_result: dict[str, Any] | None = None,
    ) -> AnalysisVersion:
        with self._lock:
            existing = self._by_deal.setdefault(deal_id, [])
            version = len(existing) + 1
            parent = existing[-1].version if existing else None
            snapshot = AnalysisVersion(
                deal_id=deal_id,
                version=version,
                parent_version=parent,
                run_id=run_id,
                document_set_hash=document_set_hash,
                created_at=_now(),
                status=status,
                mode=mode,
                sector=sector,
                size_band=size_band,
                document_type_hashes=document_type_hashes or {},
                adjusted_financials=adjusted_financials,
                diligence_result=diligence_result,
            )
            existing.append(snapshot)
            return snapshot

    def conversion_stats(self) -> dict[str, int | float]:
        """AGENTS_24/25 funnel metric: how many screened deals converted to full.

        A deal counts as *screened* if any version ran in screening mode, and as
        *converted* if it also has a later full version — the screened→full
        upgrade the plan calls "the company's best sales metric"."""
        with self._lock:
            deals = list(self._by_deal.values())
        screened = converted = 0
        for versions in deals:
            modes = [v.mode for v in versions]
            if "screening" not in modes:
                continue
            screened += 1
            first_screen = modes.index("screening")
            if "full" in modes[first_screen + 1 :]:
                converted += 1
        rate = round(converted / screened, 4) if screened else 0.0
        return {"screened": screened, "converted": converted, "conversion_rate": rate}

    def usage_rollup(self, deal_ids: list[str], *, now: datetime | None = None) -> dict[str, int]:
        """AGENTS_29.1 renewal metric: runs an org executed, by mode, QoQ.

        Org-scoped by the caller-supplied ``deal_ids`` (same posture as the
        rules changelog — the agents service does not own the deal→org map).
        Counts distinct deals touched, total runs, screening vs full, and this
        quarter vs the previous quarter so a renewal deck writes itself.

        # ponytail: version-log slice only. Q&A volume (graph), pack opens
        # (output) and credits consumed (billing) live in other services — fan
        # them in at the BFF the day the admin usage page is built.
        """
        now = now or datetime.now(UTC)
        this_q = now.year * 4 + (now.month - 1) // 3
        prev_q = this_q - 1
        wanted = set(deal_ids)
        deals = runs = screening = full = this_quarter = prev_quarter = 0
        with self._lock:
            for deal_id, versions in self._by_deal.items():
                if deal_id not in wanted or not versions:
                    continue
                deals += 1
                for v in versions:
                    runs += 1
                    if v.mode == "screening":
                        screening += 1
                    elif v.mode == "full":
                        full += 1
                    q = _quarter_index(v.created_at)
                    if q == this_q:
                        this_quarter += 1
                    elif q == prev_q:
                        prev_quarter += 1
        return {
            "deals": deals,
            "runs": runs,
            "screening_runs": screening,
            "full_runs": full,
            "runs_this_quarter": this_quarter,
            "runs_prev_quarter": prev_quarter,
            "qoq_delta": this_quarter - prev_quarter,
        }

    def list(self, deal_id: str) -> list[AnalysisVersion]:
        with self._lock:
            return list(self._by_deal.get(deal_id, []))

    def get(self, deal_id: str, version: int) -> AnalysisVersion | None:
        with self._lock:
            for v in self._by_deal.get(deal_id, []):
                if v.version == version:
                    return v
            return None

    def latest(self, deal_id: str) -> AnalysisVersion | None:
        with self._lock:
            versions = self._by_deal.get(deal_id)
            return versions[-1] if versions else None


class PostgresVersionStore(VersionStore):
    """Production version store backed by postgres (Fable review P0 #1).

    Mirrors :class:`fany_agents.harness.state.PostgresRunStore`: the in-memory
    contract is unchanged, but ``record`` also persists the append-only version
    to the ``analysis_versions`` table (schema in
    ``infra/init/agents_schema.sql``) so a restart does not lose the deal's
    version history. Constructed lazily from the DSN so the service boots
    without a live postgres. Reads re-hydrate from the table (via the parent's
    in-memory cache first) so ``list``/``get``/``latest`` survive a restart.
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

    def record(
        self,
        deal_id: str,
        *,
        run_id: str,
        document_set_hash: str,
        adjusted_financials: dict[str, Any] | None,
        status: str = "completed",
        mode: str = "full",
        sector: str | None = None,
        size_band: str | None = None,
        document_type_hashes: dict[str, str] | None = None,
        diligence_result: dict[str, Any] | None = None,
    ) -> AnalysisVersion:  # pragma: no cover - integration only
        import json

        # The next version number is authoritative from the table, not the
        # in-memory cache (which a sibling replica / restart may not have seen).
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(version), 0) FROM analysis_versions WHERE deal_id = %s",
                (deal_id,),
            )
            prior = int(cur.fetchone()[0])
        version = prior + 1
        snapshot = AnalysisVersion(
            deal_id=deal_id,
            version=version,
            parent_version=prior or None,
            run_id=run_id,
            document_set_hash=document_set_hash,
            created_at=_now(),
            status=status,
            mode=mode,
            sector=sector,
            size_band=size_band,
            document_type_hashes=document_type_hashes or {},
            adjusted_financials=adjusted_financials,
            diligence_result=diligence_result,
        )
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO analysis_versions
                       (deal_id, version, parent_version, run_id,
                        document_set_hash, status, payload)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (deal_id, version) DO NOTHING""",
                (
                    deal_id,
                    version,
                    snapshot.parent_version,
                    run_id,
                    document_set_hash,
                    status,
                    json.dumps(snapshot.model_dump(), sort_keys=True, default=str),
                ),
            )
            conn.commit()
        with self._lock:
            self._by_deal.setdefault(deal_id, []).append(snapshot)
        return snapshot

    def list(self, deal_id: str) -> list[AnalysisVersion]:  # pragma: no cover - integration only
        import json

        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload FROM analysis_versions WHERE deal_id = %s ORDER BY version",
                (deal_id,),
            )
            rows = cur.fetchall()
        return [
            AnalysisVersion.model_validate(json.loads(r[0]) if isinstance(r[0], str) else r[0])
            for r in rows
        ]

    def get(self, deal_id: str, version: int) -> AnalysisVersion | None:  # pragma: no cover
        return next((v for v in self.list(deal_id) if v.version == version), None)

    def latest(self, deal_id: str) -> AnalysisVersion | None:  # pragma: no cover
        versions = self.list(deal_id)
        return versions[-1] if versions else None

    def conversion_stats(self) -> dict[str, int | float]:  # pragma: no cover - integration only
        # ponytail: proxy — "screened AND has a full version" (screening is v1,
        # the upgrade mints a later full v), so this equals the ordered in-memory
        # check for the real workflow. A window function if funnel edge cases matter.
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT
                       COUNT(*) FILTER (WHERE screened),
                       COUNT(*) FILTER (WHERE screened AND has_full)
                   FROM (
                       SELECT deal_id,
                              bool_or(payload->>'mode' = 'screening') AS screened,
                              bool_or(payload->>'mode' = 'full')      AS has_full
                       FROM analysis_versions GROUP BY deal_id
                   ) d"""
            )
            screened, converted = (int(x) for x in cur.fetchone())
        rate = round(converted / screened, 4) if screened else 0.0
        return {"screened": screened, "converted": converted, "conversion_rate": rate}


def get_version_store(dsn: str | None = None) -> VersionStore:
    """Return a version store: postgres when a DSN is set, else in-memory."""
    if dsn:
        return PostgresVersionStore(dsn)
    return VersionStore()


class ProgressTracker:
    """Per-run stage events + preliminary flags for the SSE stage tracker."""

    #: Canonical pipeline stages, in order (for a % / n-of-m progress bar).
    STAGES = ("ingested", "extracted", "linked", "agents", "outputs", "completed")

    def __init__(self) -> None:
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._prelim: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.RLock()

    def emit(self, run_id: str, stage: str, **detail: Any) -> dict[str, Any]:
        event = {"stage": stage, "ts": _now(), **detail}
        with self._lock:
            self._events.setdefault(run_id, []).append(event)
        return event

    def add_preliminary_flags(self, run_id: str, flags: list[dict[str, Any]]) -> None:
        """Surface flags from the first completed specialist, marked PRELIMINARY."""
        with self._lock:
            self._prelim.setdefault(run_id, []).extend(flags)

    def snapshot(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            events = list(self._events.get(run_id, []))
            prelim = list(self._prelim.get(run_id, []))
        done = {e["stage"] for e in events}
        current = next((s for s in reversed(self.STAGES) if s in done), None)
        complete = "completed" in done
        # Honest labelling: these flags are only PRELIMINARY while the run is
        # still going. Once it completes they are the real, final flags — don't
        # keep a scary "PRELIMINARY" badge on finished output.
        status = "FINAL" if complete else "PRELIMINARY"
        return {
            "run_id": run_id,
            "stages": events,
            "current_stage": current,
            "stages_total": len(self.STAGES),
            "stages_done": len(done & set(self.STAGES)),
            "preliminary_flags": [{**f, "status": status} for f in prelim],
            "complete": complete,
        }


__all__ = ["PostgresVersionStore", "ProgressTracker", "VersionStore", "get_version_store"]
