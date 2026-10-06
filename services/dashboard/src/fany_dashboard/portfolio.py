"""Portfolio monitoring: recurring snapshots + quarterly delta (AGENTS_27).

The PRD's year-2 recurring-revenue line (EUR 800/company/month) and Moat 3
(workflow lock-in on Fany-normalised financials) do not need a new engine: a
portfolio company is a *drip-fed data room*. Each quarter's upload is one more
analysis version, and the quarterly deliverable is the AGENTS_23 delta memo —
``fany_config.diff_analyses`` over the prior snapshot and the new one. Drift
flags reuse the same vocabulary: a "one-off" adjustment that recurs across
quarters is the flag a board member pays for.

Fund scoping is enforced HERE, where the data lives: every read/write that
takes a ``company_id`` also takes the caller's ``fund_id`` and refuses a
mismatch, so no BFF route (or future caller) can forget the boundary.
"""

from __future__ import annotations

import threading
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Any

from fany_config import AdjustedFinancials, AnalysisDiff, diff_analyses
from fany_config.portfolio_pricing import prorate_month

#: Fallback rationale substrings marking a claimed one-off add-back, used only
#: when the producer didn't set the structured ``AdjustmentLine.one_off``.
_ONE_OFF_MARKERS = ("one-off", "one off", "non-recurring", "nonrecurring", "exceptional")


#: AdjustedFinancials.status of a snapshot typed into the manual portal form.
#: Only engine-derived snapshots (a completed run's output) are verified
#: Fany-normalised baselines (REVIEW_OPUS_OCT H1).
MANUAL_STATUS = "unverified"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def is_engine_derived(snapshot: RecurringSnapshot) -> bool:
    return snapshot.adjusted_financials.get("status") != MANUAL_STATUS


@dataclass(frozen=True)
class PortfolioCompany:
    """A company in a fund's portfolio (1:many recurring snapshots)."""

    id: str
    fund_id: str
    name: str
    currency: str = "EUR"
    status: str = "active"  # active | divested | watchlist
    registered_at: str = ""  # ISO timestamp; monitoring (and billing) starts here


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
    """Fund-scoped store of portfolio companies and their recurring snapshots."""

    def __init__(self) -> None:
        self._companies: dict[str, PortfolioCompany] = {}
        self._snapshots: dict[str, list[RecurringSnapshot]] = {}
        self._lock = threading.RLock()

    # -- companies ---------------------------------------------------------
    def add_company(self, company: PortfolioCompany) -> PortfolioCompany:
        """Register (or update, same fund only) a portfolio company.

        Re-registering an existing id under a *different* fund is refused —
        otherwise any caller could re-parent a company and read its snapshots
        through the other fund's grid.
        """
        if not company.registered_at:
            company = replace(company, registered_at=_now())
        with self._lock:
            existing = self._companies.get(company.id)
            if existing is not None:
                if existing.fund_id != company.fund_id:
                    raise PermissionError(f"company {company.id} belongs to another fund")
                # Keep the original monitoring start; an update is not a re-onboarding.
                company = replace(company, registered_at=existing.registered_at)
            self._companies[company.id] = company
        return company

    def get_company(self, fund_id: str, company_id: str) -> PortfolioCompany:
        """Return the company iff it belongs to ``fund_id`` (LookupError otherwise)."""
        with self._lock:
            company = self._companies.get(company_id)
        if company is None or company.fund_id != fund_id:
            # One error for "missing" and "not yours": no existence oracle.
            raise LookupError(f"no company {company_id} in fund {fund_id}")
        return company

    def list_companies(self, fund_id: str) -> list[PortfolioCompany]:
        with self._lock:
            return [c for c in self._companies.values() if c.fund_id == fund_id]

    # -- snapshots ---------------------------------------------------------
    def record_snapshot(
        self,
        fund_id: str,
        company_id: str,
        *,
        period: str,
        adjusted_financials: dict[str, Any],
        deal_id: str | None = None,
    ) -> RecurringSnapshot:
        """Append (or replace) the snapshot for a company's period.

        Validates the payload against :class:`AdjustedFinancials` at WRITE
        time (raising ``ValueError``) so a malformed upload can never poison
        the read paths that re-parse it. Re-uploading the same period replaces
        the prior snapshot rather than minting a duplicate — a corrected
        quarterly file is not a new quarter.
        """
        self.get_company(fund_id, company_id)
        parsed = AdjustedFinancials.model_validate(adjusted_financials)  # raises on bad payload
        snapshot = RecurringSnapshot(
            company_id=company_id,
            period=period,
            deal_id=deal_id,
            adjusted_financials=adjusted_financials,
            created_at=_now(),
        )
        object.__setattr__(snapshot, "_financials", parsed)  # parse once, reads reuse
        with self._lock:
            existing = self._snapshots.setdefault(company_id, [])
            existing[:] = [s for s in existing if s.period != period]
            existing.append(snapshot)
            existing.sort(key=lambda s: s.period)
        return snapshot

    def is_billable(self, company_id: str) -> bool:
        """Monitoring is billed only once a quarter has gone through the engine.

        A company whose only snapshots were typed in is a spreadsheet, not
        Fany-normalised monitoring (REVIEW_OPUS_OCT H1).
        """
        return any(is_engine_derived(s) for s in self._list_snapshots(company_id))

    def list_snapshots(self, fund_id: str, company_id: str) -> list[RecurringSnapshot]:
        self.get_company(fund_id, company_id)
        return self._list_snapshots(company_id)

    def _list_snapshots(self, company_id: str) -> list[RecurringSnapshot]:
        with self._lock:
            return list(self._snapshots.get(company_id, []))

    # -- derived views (internal: called on companies already fund-checked) --
    def ebitda_sparkline(self, company_id: str) -> list[dict[str, Any]]:
        """Adjusted EBITDA per period, oldest first (the portfolio grid trend).

        Periods whose payload carries no adjusted EBITDA (e.g. a revenue-only
        quarter) are skipped — a null would render as a false plunge to zero.
        """
        out: list[dict[str, Any]] = []
        for snap in self._list_snapshots(company_id):
            af = _as_financials(snap)
            if af.adjusted.ebitda is not None:
                out.append({"period": snap.period, "adjusted_ebitda": af.adjusted.ebitda})
        return out

    def quarter_delta(self, company_id: str) -> AnalysisDiff | None:
        """Delta memo between the two most recent snapshots (None if <2)."""
        snaps = self._list_snapshots(company_id)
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
        snaps = self._list_snapshots(company_id)
        seen: dict[str, dict[str, Any]] = {}
        for snap in snaps:
            af = _as_financials(snap)
            for adj in af.adjustments:
                if not _is_one_off(adj):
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


def company_months(companies: list[PortfolioCompany], period: str) -> float:
    """Sum of prorated company-months for a billing period (``YYYY-MM``).

    A company registered mid-month bills for the days it was actually
    monitored (:func:`fany_config.portfolio_pricing.prorate_month`); one
    registered after the period bills nothing.
    """
    year, month = int(period[:4]), int(period[5:7])
    days_in_month = monthrange(year, month)[1]
    start, end = date(year, month, 1), date(year, month, days_in_month)
    total = 0.0
    for company in companies:
        registered = (
            date.fromisoformat(company.registered_at[:10]) if company.registered_at else start
        )
        if registered > end:
            continue
        active_days = (end - max(registered, start)).days + 1
        total += prorate_month(active_days, days_in_month)
    return round(total, 4)


class PostgresPortfolioStore(PortfolioStore):
    """Production portfolio store backed by postgres.

    Mirrors :class:`fany_agents.versions.PostgresVersionStore`: the in-memory
    contract is unchanged, but companies and snapshots also persist to the
    ``portfolio_company`` / ``recurring_snapshot`` tables (schema in
    ``infra/init/portfolio_schema.sql``) and reads re-hydrate from them, so a
    restart cannot zero a fund's grid or its monthly bill.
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

    def _hydrate_company(self, company_id: str) -> None:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, fund_id, name, currency, status, created_at"
                " FROM portfolio_company WHERE id = %s",
                (company_id,),
            )
            row = cur.fetchone()
        if row is None:
            return
        with self._lock:
            self._companies[row[0]] = PortfolioCompany(
                id=row[0],
                fund_id=row[1],
                name=row[2],
                currency=row[3],
                status=row[4],
                registered_at=row[5].isoformat(),
            )

    def add_company(self, company: PortfolioCompany) -> PortfolioCompany:  # pragma: no cover
        self._hydrate_company(company.id)
        company = super().add_company(company)
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO portfolio_company (id, fund_id, name, currency, status)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE
                       SET name = EXCLUDED.name, currency = EXCLUDED.currency,
                           status = EXCLUDED.status""",
                (company.id, company.fund_id, company.name, company.currency, company.status),
            )
            conn.commit()
        return company

    def get_company(self, fund_id: str, company_id: str) -> PortfolioCompany:  # pragma: no cover
        with self._lock:
            missing = company_id not in self._companies
        if missing:
            self._hydrate_company(company_id)
        return super().get_company(fund_id, company_id)

    def list_companies(self, fund_id: str) -> list[PortfolioCompany]:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, fund_id, name, currency, status, created_at"
                " FROM portfolio_company WHERE fund_id = %s",
                (fund_id,),
            )
            rows = cur.fetchall()
        with self._lock:
            for row in rows:
                self._companies[row[0]] = PortfolioCompany(
                    id=row[0],
                    fund_id=row[1],
                    name=row[2],
                    currency=row[3],
                    status=row[4],
                    registered_at=row[5].isoformat(),
                )
        return super().list_companies(fund_id)

    def record_snapshot(
        self,
        fund_id: str,
        company_id: str,
        *,
        period: str,
        adjusted_financials: dict[str, Any],
        deal_id: str | None = None,
    ) -> RecurringSnapshot:  # pragma: no cover - integration only
        import json

        from fany_config.ids import new_id

        snapshot = super().record_snapshot(
            fund_id,
            company_id,
            period=period,
            adjusted_financials=adjusted_financials,
            deal_id=deal_id,
        )
        conn = self._connect()
        with conn, conn.cursor() as cur:  # one transaction
            cur.execute(
                "DELETE FROM recurring_snapshot" " WHERE portfolio_company_id = %s AND period = %s",
                (company_id, period),
            )
            cur.execute(
                """INSERT INTO recurring_snapshot
                       (id, portfolio_company_id, deal_id, period, adjusted_financials)
                   VALUES (%s, %s, %s, %s, %s)""",
                (new_id(), company_id, deal_id, period, json.dumps(adjusted_financials)),
            )
            conn.commit()
        return snapshot

    def _list_snapshots(self, company_id: str) -> list[RecurringSnapshot]:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT deal_id, period, adjusted_financials, created_at"
                " FROM recurring_snapshot WHERE portfolio_company_id = %s ORDER BY period",
                (company_id,),
            )
            rows = cur.fetchall()
        import json

        return [
            RecurringSnapshot(
                company_id=company_id,
                period=r[1],
                deal_id=r[0],
                adjusted_financials=json.loads(r[2]) if isinstance(r[2], str) else r[2],
                created_at=r[3].isoformat(),
            )
            for r in rows
        ]


def _as_financials(snapshot: RecurringSnapshot) -> AdjustedFinancials:
    cached = getattr(snapshot, "_financials", None)
    if cached is None:
        cached = AdjustedFinancials.model_validate(snapshot.adjusted_financials)
        object.__setattr__(snapshot, "_financials", cached)
    return cached


def _is_one_off(adj: Any) -> bool:
    if adj.one_off is not None:
        return bool(adj.one_off)
    low = adj.rationale.lower()
    return any(marker in low for marker in _ONE_OFF_MARKERS)


# Process-wide store; postgres-backed when DASHBOARD_DATABASE_URL is set (the
# ARR product bills from this state, so production must survive restarts).
_STORE: PortfolioStore | None = None


def get_store() -> PortfolioStore:
    global _STORE
    if _STORE is None:
        import os

        dsn = os.environ.get("DASHBOARD_DATABASE_URL")
        _STORE = PostgresPortfolioStore(dsn) if dsn else PortfolioStore()
    return _STORE


__all__ = [
    "PortfolioCompany",
    "PortfolioStore",
    "PostgresPortfolioStore",
    "RecurringSnapshot",
    "company_months",
    "get_store",
]
