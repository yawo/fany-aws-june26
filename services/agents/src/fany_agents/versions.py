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
                adjusted_financials=adjusted_financials,
            )
            existing.append(snapshot)
            return snapshot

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


__all__ = ["ProgressTracker", "VersionStore"]
