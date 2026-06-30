"""IFRS normalisation coverage metric (FULL_REVIEW_1 C4).

The PRD Layer 2 calls the IFRS normalisation mapping "months of work and
significant IP." There was no metric for "what % of reported labels normalise
deterministically vs. via LLM vs. pending_review," so the team could not tell
when the mapping is "good enough." This module turns that into a measurable
burn-down: a :class:`CoverageStats` counter records the ``via`` outcome of
each normalisation, and :func:`coverage_report` returns the
deterministic/fuzzy/llm/pending_review split.

Hermetic by default: the counter is process-local (no DB); the graph service
mounts it at ``GET /ifrs/coverage`` and the admin panel's LLM-providers view
can read it via the BFF. A future postgres-backed counter persists the split
per jurisdiction across deals; the contract (``CoverageStats``) is unchanged.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

#: The ``via`` outcomes the normaliser records (see normaliser.NormalisationResult.via).
VIAS = ("deterministic", "fuzzy", "llm", "none")

#: A normalisation with confidence < REVIEW_THRESHOLD is pending_review
#: regardless of via; the normaliser sets status="pending_review" then.
REVIEW_STATUS = "pending_review"


@dataclass
class CoverageStats:
    """Thread-safe counter for IFRS normalisation outcomes (FULL_REVIEW_1 C4)."""

    _counts: dict[str, int] = field(default_factory=dict)
    _pending: int = 0
    _total: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, *, via: str, status: str) -> None:
        """Record one normalisation outcome.

        ``via`` is the normaliser's resolution path
        (deterministic/fuzzy/llm/none); ``status`` is "ok" or "pending_review".
        """
        with self._lock:
            self._counts[via] = self._counts.get(via, 0) + 1
            self._total += 1
            if status == REVIEW_STATUS:
                self._pending += 1

    def snapshot(self) -> dict[str, Any]:
        """Return ``{total, by_via, deterministic_pct, pending_review_pct}``.

        Percentages are 0.0 when no normalisations have been recorded (so a
        fresh boot reports 0% coverage, not a division-by-zero). ``by_via`` is
        a deterministic/fuzzy/llm/none split with counts + pct each.
        """
        with self._lock:
            total = self._total
            by_via: dict[str, Any] = {}
            for via in VIAS:
                count = self._counts.get(via, 0)
                by_via[via] = {
                    "count": count,
                    "pct": round(count / total, 4) if total else 0.0,
                }
            return {
                "total": total,
                "by_via": by_via,
                "deterministic_pct": round(self._counts.get("deterministic", 0) / total, 4)
                if total
                else 0.0,
                "pending_review_pct": round(self._pending / total, 4) if total else 0.0,
            }

    def reset(self) -> None:
        """Clear the counters (tests)."""
        with self._lock:
            self._counts.clear()
            self._pending = 0
            self._total = 0


#: Process-wide singleton so the graph API + the normaliser share one counter.
_STATS = CoverageStats()


def get_coverage_stats() -> CoverageStats:
    """Return the process-wide coverage counter."""
    return _STATS


def coverage_report() -> dict[str, Any]:
    """Return the current coverage snapshot (deterministic/fuzzy/llm/none split)."""
    return _STATS.snapshot()


__all__ = [
    "CoverageStats",
    "REVIEW_STATUS",
    "VIAS",
    "coverage_report",
    "get_coverage_stats",
]
