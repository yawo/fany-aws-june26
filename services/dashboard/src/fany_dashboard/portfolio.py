"""Portfolio monitoring: recurring snapshots + quarterly delta (AGENTS_27).

The PRD's year-2 recurring-revenue line (EUR 800/company/month) and Moat 3
(workflow lock-in on Fany-normalised financials) do not need a new engine: a
portfolio company is a *drip-fed data room*. Each quarter's upload is one more
analysis version, and the quarterly deliverable is the AGENTS_23 delta memo —
``fany_config.diff_analyses`` over the prior snapshot and the new one. Drift
flags reuse the same vocabulary: a "one-off" adjustment that recurs across
quarters is the flag a board member pays for.

# ponytail: in-memory store with a Postgres subclass, mirroring
# fany_agents.versions.VersionStore. Schema in infra/init/portfolio_schema.sql.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fany_config import AdjustedFinancials, AnalysisDiff, diff_analyses

#: Rationale substrings that mark an adjustment as a claimed one-off add-back.
#: A one-off that recurs across quarters is not a one-off — that is the drift.
_ONE_OFF_MARKERS = ("one-off", "one off", "non-recurring", "nonrecurring", "exceptional")


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class PortfolioCompany:
    """A company in a fund's portfolio (1:many recurring snapshots)."""

    id: str
    fund_id: str
    name: str
    currency: str = "EUR"
    status: str = "active"  # active | divested | watchlist


@dataclass(frozen=True)
class RecurringSnapshot:
    """A Fany-normalised baseline at one period (e.g. '2026-Q2').

    ``adjusted_financials`` is a full :class:`AdjustedFinancials` payload — the
    same contract a deal run produces, so the delta engine is reused verbatim.
    ``deal_id`` records the deal (acquisition or prior quarter) it was seeded
    from — the deal→portfolio handoff (AGENTS_27 item 2) is one FK.
    """

    company_id: str
    period: str
    deal_id: str | None
    adjusted_financials: dict[str, Any]
    created_at: str = ""


class PortfolioStore:
    """Org-scoped store of portfolio companies and their recurring snapshots."""

    def __init__(self) -> None:
        self._companies: dict[str, PortfolioCompany] = {}
        self._snapshots: dict[str, list[RecurringSnapshot]] = {}
        self._lock = threading.RLock()

    # -- companies ---------------------------------------------------------
    def add_company(self, company: PortfolioCompany) -> PortfolioCompany:
        with self._lock:
            self._companies[company.id] = company
        return company

    def get_company(self, company_id: str) -> PortfolioCompany | None:
        with self._lock:
            return self._companies.get(company_id)

    def list_companies(self, fund_id: str) -> list[PortfolioCompany]:
        with self._lock:
            return [c for c in self._companies.values() if c.fund_id == fund_id]

    # -- snapshots ---------------------------------------------------------
    def record_snapshot(
        self,
        company_id: str,
        *,
        period: str,
        adjusted_financials: dict[str, Any],
        deal_id: str | None = None,
    ) -> RecurringSnapshot:
        """Append (or replace) the snapshot for a company's period.

        Re-uploading the same period replaces the prior snapshot rather than
        minting a duplicate — a corrected quarterly file is not a new quarter.
        """
        snapshot = RecurringSnapshot(
            company_id=company_id,
            period=period,
            deal_id=deal_id,
            adjusted_financials=adjusted_financials,
            created_at=_now(),
        )
        with self._lock:
            existing = self._snapshots.setdefault(company_id, [])
            existing[:] = [s for s in existing if s.period != period]
            existing.append(snapshot)
            existing.sort(key=lambda s: s.period)
        return snapshot

    def list_snapshots(self, company_id: str) -> list[RecurringSnapshot]:
        with self._lock:
            return list(self._snapshots.get(company_id, []))

    # -- derived views -----------------------------------------------------
    def ebitda_sparkline(self, company_id: str) -> list[dict[str, Any]]:
        """Adjusted EBITDA per period, oldest first (the portfolio grid trend)."""
        out: list[dict[str, Any]] = []
        for snap in self.list_snapshots(company_id):
            af = _as_financials(snap)
            out.append({"period": snap.period, "adjusted_ebitda": af.adjusted.ebitda})
        return out

    def quarter_delta(self, company_id: str) -> AnalysisDiff | None:
        """Delta memo between the two most recent snapshots (None if <2)."""
        snaps = self.list_snapshots(company_id)
        if len(snaps) < 2:
            return None
        before, after = _as_financials(snaps[-2]), _as_financials(snaps[-1])
        return diff_analyses(
            before,
            after,
            from_version=len(snaps) - 1,
            to_version=len(snaps),
        )

    def drift_flags(self, company_id: str) -> list[dict[str, Any]]:
        """One-off add-backs that have recurred across quarters.

        The plan's headline example: *"the 'one-off' restructuring cost has now
        appeared three quarters running."* An adjustment is identified across
        periods by (rule_id or normalised rationale); a claimed one-off present
        in >=2 distinct periods is no longer a one-off, so it drifts.
        """
        snaps = self.list_snapshots(company_id)
        seen: dict[str, dict[str, Any]] = {}
        for snap in snaps:
            af = _as_financials(snap)
            for adj in af.adjustments:
                if not _is_one_off(adj.rationale):
                    continue
                key = adj.rule_id or adj.rationale.strip().lower()
                entry = seen.setdefault(key, {"periods": set(), "rationale": adj.rationale})
                entry["periods"].add(snap.period)
        flags: list[dict[str, Any]] = []
        for key, entry in seen.items():
            periods = sorted(entry["periods"])
            if len(periods) >= 2:
                flags.append(
                    {
                        "kind": "recurring_one_off",
                        "identity": key,
                        "rationale": entry["rationale"],
                        "quarters": len(periods),
                        "periods": periods,
                        "materiality": "high" if len(periods) >= 3 else "medium",
                    }
                )
        return flags


def _as_financials(snapshot: RecurringSnapshot) -> AdjustedFinancials:
    return AdjustedFinancials.model_validate(snapshot.adjusted_financials)


def _is_one_off(rationale: str) -> bool:
    low = rationale.lower()
    return any(marker in low for marker in _ONE_OFF_MARKERS)


# Process-wide store: the dashboard aggregator owns no DB of its own, so the
# portfolio store is the one piece of dashboard-owned state. Swap for a
# postgres-backed store (schema in infra/init/portfolio_schema.sql) when
# durability across restarts matters.
_STORE = PortfolioStore()


def get_store() -> PortfolioStore:
    return _STORE


__all__ = [
    "PortfolioCompany",
    "PortfolioStore",
    "RecurringSnapshot",
    "get_store",
]
