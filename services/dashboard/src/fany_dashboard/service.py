"""Dashboard aggregation service (AGENTS_12).

:class:`DashboardService` composes the four dashboard widgets — summary,
pipeline, recent analyses, usage — by fanning out to the upstream services
through the :mod:`fany_dashboard.clients` protocols. It owns no database
state of its own; it only aggregates.

Robust to partial upstream outages: each fan-out method records the name of
any upstream that failed into a ``degraded`` list rather than raising, so the
browser always gets a partial-but-honest response (mirrors the
hermetic-by-default posture used across the fany services).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fany_dashboard.clients import (
    AgentsClientProtocol,
    AgentsRun,
    AuditClientProtocol,
    DealRow,
    IngestionClientProtocol,
    LicenseSource,
    OutputClientProtocol,
    OutputOnePage,
    TeamsClientProtocol,
)

log = logging.getLogger("fany_dashboard")


@dataclass(frozen=True)
class PrincipalContext:
    """The principal the dashboard is aggregating for.

    The portal BFF resolves this from the bearer token (the same
    ``Principal`` AGENTS_10 issues) and passes it server-side to the dashboard
    service. The dashboard service never trusts a browser-supplied id.
    """

    principal_id: str
    client_id: str
    #: Deals this principal may see. ``None`` = every deal of the client; an
    #: empty set = none (fail closed: a forgotten list must not widen access,
    #: REVIEW_OPUS_OCT M1).
    deal_ids: frozenset[str] | None = None

    def can_see(self, deal_id: str) -> bool:
        return self.deal_ids is None or deal_id in self.deal_ids


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _ebitda_delta_pct(run: AgentsRun) -> float | None:
    """Reported -> adjusted EBITDA delta %, or ``None`` when undefendable.

    Derived from the run's ``AdjustedFinancials`` exactly the way the one-page
    PDF derives it (AGENTS_09), so the dashboard and the PDF never disagree.
    """
    af = run.adjusted_financials
    if not isinstance(af, dict):
        return None
    reported = af.get("reported")
    adjusted = af.get("adjusted")
    if not isinstance(reported, dict) or not isinstance(adjusted, dict):
        return None
    r = reported.get("ebitda")
    a = adjusted.get("ebitda")
    if not isinstance(r, int | float) or not isinstance(a, int | float):
        return None
    if abs(float(r)) < 1e-9:
        return None
    return (float(a) - float(r)) / abs(float(r))


def _signal_for_run(run: AgentsRun) -> str | None:
    """Derive the PRD one-page signal for a run, reusing AGENTS_09's policy.

    The dashboard must not invent its own signal vocabulary; it imports
    :func:`fany_output.contracts.signal_for` so the one-page PDF and the
    dashboard widget always agree. Returns ``None`` when the run has no
    adjusted financials to derive a signal from.
    """
    af = run.adjusted_financials
    if not isinstance(af, dict):
        return None
    reported = af.get("reported")
    adjusted = af.get("adjusted")
    if not isinstance(reported, dict) or not isinstance(adjusted, dict):
        return None
    r = reported.get("ebitda")
    a = adjusted.get("ebitda")
    confidence = run.confidence
    if confidence is None:
        return None
    # Flags aren't surfaced per-run in the dashboard fan-out (they live in the
    # audit trail); the signal derivation degrades gracefully to the
    # confidence + ebitda delta branch of the policy, which is the honest
    # subset we can defend from the run envelope alone.
    flags = af.get("flags")
    materiality_bands: list[str] = []
    if isinstance(flags, list):
        for f in flags:
            if isinstance(f, dict):
                m = f.get("materiality")
                if isinstance(m, str):
                    materiality_bands.append(m)
    from fany_output.contracts import signal_for

    sig = signal_for(
        confidence=float(confidence),
        materiality_bands=materiality_bands,
        reported_ebitda=float(r) if isinstance(r, int | float) else None,
        adjusted_ebitda=float(a) if isinstance(a, int | float) else None,
    )
    return str(sig.value)


@dataclass
class SummaryResponse:
    principal_id: str
    deals_total: int
    active: int
    completed: int
    credits_used: int
    credits_remaining: int
    license_tier: str
    generated_at: str
    degraded: list[str] = field(default_factory=list)


@dataclass
class PipelineCard:
    deal_id: str
    client_id: str
    company: str
    last_activity: str | None
    ebitda_delta_pct: float | None
    latest_run_id: str | None
    latest_signal: str | None


@dataclass
class PipelineColumn:
    status: str
    deals: list[PipelineCard]


@dataclass
class PipelineResponse:
    principal_id: str
    columns: list[PipelineColumn]
    generated_at: str
    degraded: list[str] = field(default_factory=list)


@dataclass
class RecentAnalysis:
    deal_id: str
    client_id: str
    company: str
    run_id: str
    finished_at: str | None
    signal: str | None
    confidence: float | None
    one_page_pdf_url: str | None


@dataclass
class RecentAnalysesResponse:
    principal_id: str
    analyses: list[RecentAnalysis]
    generated_at: str
    degraded: list[str] = field(default_factory=list)


@dataclass
class UsageResponse:
    principal_id: str
    license_tier: str
    deals_this_quarter: int
    deals_included: int
    overage_deals: int
    credits_used: int
    credits_remaining: int
    generated_at: str
    degraded: list[str] = field(default_factory=list)


def _quarter_start(now: datetime) -> datetime:
    """Return the UTC start-of-quarter for ``now``."""
    q_month = ((now.month - 1) // 3) * 3 + 1  # 1, 4, 7, 10
    return now.replace(month=q_month, day=1, hour=0, minute=0, second=0, microsecond=0)


class DashboardService:
    """Pure aggregator composing the four dashboard widgets.

    Wired with injectable upstream protocols so hermetic tests pass in-memory
    stubs; production wires :class:`HttpDashboardClients`.
    """

    def __init__(
        self,
        *,
        ingestion: IngestionClientProtocol,
        agents: AgentsClientProtocol,
        audit: AuditClientProtocol,
        output: OutputClientProtocol,
        license_source: LicenseSource,
        teams: TeamsClientProtocol | None = None,
    ) -> None:
        self.ingestion = ingestion
        self.agents = agents
        self.audit = audit
        self.output = output
        self.license_source = license_source
        self.teams = teams

    def _team_filter_deal_ids(self, team_id: str | None, degraded: list[str]) -> set[str] | None:
        """Return the set of deal ids for a team, or None (no filter) when unset.

        A teams-service fan-out failure is recorded into ``degraded`` and treated
        as "no filter" so the dashboard degrades to the full pipeline rather than
        emptying it (mirrors the partial-outage posture across the other widgets).
        """
        if not team_id:
            return None
        if self.teams is None:
            return None
        try:
            return set(self.teams.team_deal_ids(team_id))
        except Exception as exc:
            log.warning("teams fan-out failed: %s", exc)
            degraded.append("teams")
            return None

    # ----------------------------------------------------------- summary

    def summary(self, ctx: PrincipalContext, *, team_id: str | None = None) -> SummaryResponse:
        degraded: list[str] = []
        deals: list[DealRow] = []
        try:
            deals = self.ingestion.list_deals(client_id=ctx.client_id)
        except Exception as exc:
            log.warning("ingestion fan-out failed: %s", exc)
            degraded.append("ingestion")
        deals = [d for d in deals if ctx.can_see(d.ulid)]
        active = sum(1 for d in deals if d.status in ("pending", "in_progress"))
        completed = sum(1 for d in deals if d.status == "completed")
        tier = self.license_source.tier(client_id=ctx.client_id)
        included = self.license_source.deals_included(client_id=ctx.client_id)
        credits_used = len(deals)
        credits_remaining = max(0, included - credits_used)
        return SummaryResponse(
            principal_id=ctx.principal_id,
            deals_total=len(deals),
            active=active,
            completed=completed,
            credits_used=credits_used,
            credits_remaining=credits_remaining,
            license_tier=tier,
            generated_at=_now_iso(),
            degraded=degraded,
        )

    # ----------------------------------------------------------- pipeline

    def pipeline(self, ctx: PrincipalContext, *, team_id: str | None = None) -> PipelineResponse:
        degraded: list[str] = []
        deals: list[DealRow] = []
        try:
            deals = self.ingestion.list_deals(client_id=ctx.client_id)
        except Exception as exc:
            log.warning("ingestion fan-out failed: %s", exc)
            degraded.append("ingestion")
        deals = [d for d in deals if ctx.can_see(d.ulid)]
        team_deal_ids = self._team_filter_deal_ids(team_id, degraded)
        if team_deal_ids is not None:
            deals = [d for d in deals if d.ulid in team_deal_ids]

        runs_by_deal: dict[str, list[AgentsRun]] = {}
        try:
            all_runs = self.agents.list_runs()
            for r in all_runs:
                runs_by_deal.setdefault(r.deal_id, []).append(r)
            for rs in runs_by_deal.values():
                rs.sort(key=lambda r: r.started_at, reverse=True)
        except Exception as exc:
            log.warning("agents fan-out failed: %s", exc)
            degraded.append("agents")

        columns: dict[str, list[PipelineCard]] = {
            "pending": [],
            "in_progress": [],
            "completed": [],
        }
        for d in deals:
            runs = runs_by_deal.get(d.ulid, [])
            latest = runs[0] if runs else None
            last_activity = self._last_activity(ctx, d.ulid, latest, degraded)
            card = PipelineCard(
                deal_id=d.ulid,
                client_id=d.client_id,
                company=d.client_id,  # company name not modelled yet in ingestion
                last_activity=last_activity,
                ebitda_delta_pct=_ebitda_delta_pct(latest) if latest else None,
                latest_run_id=latest.run_id if latest else None,
                latest_signal=_signal_for_run(latest) if latest else None,
            )
            status = d.status if d.status in columns else "pending"
            columns[status].append(card)
        return PipelineResponse(
            principal_id=ctx.principal_id,
            columns=[PipelineColumn(status=s, deals=cols) for s, cols in columns.items()],
            generated_at=_now_iso(),
            degraded=degraded,
        )

    # ------------------------------------------------------ recent analyses

    def recent_analyses(self, ctx: PrincipalContext, *, limit: int = 10) -> RecentAnalysesResponse:
        degraded: list[str] = []
        runs: list[AgentsRun] = []
        try:
            runs = self.agents.list_runs()
        except Exception as exc:
            log.warning("agents fan-out failed: %s", exc)
            degraded.append("agents")
        runs = [r for r in runs if ctx.can_see(r.deal_id)]
        runs.sort(
            key=lambda r: r.finished_at or r.started_at,
            reverse=True,
        )
        runs = runs[:limit]

        deals_by_id: dict[str, DealRow] = {}
        try:
            for d in self.ingestion.list_deals(client_id=ctx.client_id):
                deals_by_id[d.ulid] = d
        except Exception as exc:
            log.warning("ingestion fan-out failed: %s", exc)
            degraded.append("ingestion")

        analyses: list[RecentAnalysis] = []
        for r in runs:
            deal = deals_by_id.get(r.deal_id)
            company = deal.client_id if deal else r.deal_id
            client_id = deal.client_id if deal else ctx.client_id
            one_page_url: str | None = None
            try:
                op: OutputOnePage = self.output.one_page(r.deal_id)
                one_page_url = op.one_page_pdf_url or None
            except Exception as exc:
                log.debug("output one_page fan-out failed for %s: %s", r.deal_id, exc)
                degraded.append("output")
            analyses.append(
                RecentAnalysis(
                    deal_id=r.deal_id,
                    client_id=client_id,
                    company=company,
                    run_id=r.run_id,
                    finished_at=r.finished_at,
                    signal=_signal_for_run(r),
                    confidence=r.confidence,
                    one_page_pdf_url=one_page_url,
                )
            )
        return RecentAnalysesResponse(
            principal_id=ctx.principal_id,
            analyses=analyses,
            generated_at=_now_iso(),
            degraded=degraded,
        )

    # --------------------------------------------------------------- usage

    def usage(self, ctx: PrincipalContext) -> UsageResponse:
        degraded: list[str] = []
        runs: list[AgentsRun] = []
        try:
            runs = self.agents.list_runs()
        except Exception as exc:
            log.warning("agents fan-out failed: %s", exc)
            degraded.append("agents")
        runs = [r for r in runs if ctx.can_see(r.deal_id)]
        now = datetime.now(UTC)
        q_start = _quarter_start(now)
        deals_this_quarter = 0
        seen_deals: set[str] = set()
        for r in runs:
            ts_str = r.finished_at or r.started_at
            try:
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                continue
            if ts >= q_start and r.deal_id not in seen_deals:
                seen_deals.add(r.deal_id)
                deals_this_quarter += 1
        tier = self.license_source.tier(client_id=ctx.client_id)
        included = self.license_source.deals_included(client_id=ctx.client_id)
        overage = max(0, deals_this_quarter - included)
        return UsageResponse(
            principal_id=ctx.principal_id,
            license_tier=tier,
            deals_this_quarter=deals_this_quarter,
            deals_included=included,
            overage_deals=overage,
            credits_used=deals_this_quarter,
            credits_remaining=max(0, included - deals_this_quarter),
            generated_at=_now_iso(),
            degraded=degraded,
        )

    # ----------------------------------------------------------- helpers

    def _last_activity(
        self,
        ctx: PrincipalContext,
        deal_id: str,
        latest_run: AgentsRun | None,
        degraded: list[str],
    ) -> str | None:
        """Best last-activity timestamp: latest audit event, else run, else deal."""
        try:
            events = self.audit.events(deal_id=deal_id, limit=1)
            if events:
                return events[0].ts or None
        except Exception as exc:
            log.debug("audit fan-out failed for %s: %s", deal_id, exc)
            if "audit" not in degraded:
                degraded.append("audit")
        if latest_run is not None:
            return latest_run.finished_at or latest_run.started_at
        return None


__all__ = [
    "DashboardService",
    "PipelineCard",
    "PipelineColumn",
    "PipelineResponse",
    "PrincipalContext",
    "RecentAnalysis",
    "RecentAnalysesResponse",
    "SummaryResponse",
    "UsageResponse",
]
