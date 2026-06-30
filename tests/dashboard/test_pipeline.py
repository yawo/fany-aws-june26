"""Dashboard pipeline grouping (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, DEAL_A, DEAL_B, DEAL_C, PRINCIPAL


def _ctx() -> PrincipalContext:
    return PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)


def test_pipeline_groups_by_status(service) -> None:
    resp = service.pipeline(_ctx())
    by_status = {c.status: c.deals for c in resp.columns}
    assert {c.status for c in resp.columns} == {"pending", "in_progress", "completed"}
    assert {d.deal_id for d in by_status["pending"]} == {DEAL_C}
    assert {d.deal_id for d in by_status["in_progress"]} == {DEAL_A}
    assert {d.deal_id for d in by_status["completed"]} == {DEAL_B}


def test_pipeline_card_has_ebitda_delta_and_signal(service) -> None:
    resp = service.pipeline(_ctx())
    in_progress = next(c for c in resp.columns if c.status == "in_progress")
    card_a = next(d for d in in_progress.deals if d.deal_id == DEAL_A)
    # DEAL_A: reported 2.5M -> adjusted 2.75M => +10%
    assert card_a.ebitda_delta_pct is not None
    assert abs(card_a.ebitda_delta_pct - 0.10) < 1e-6
    assert card_a.latest_run_id is not None
    assert card_a.latest_signal is not None
    # DEAL_B: reported 3.0M -> adjusted 2.4M => -20% (high materiality flag)
    completed = next(c for c in resp.columns if c.status == "completed")
    card_b = next(d for d in completed.deals if d.deal_id == DEAL_B)
    assert card_b.ebitda_delta_pct is not None
    assert abs(card_b.ebitda_delta_pct - (-0.20)) < 1e-6


def test_pipeline_last_activity_uses_audit_event(service) -> None:
    resp = service.pipeline(_ctx())
    in_progress = next(c for c in resp.columns if c.status == "in_progress")
    card_a = next(d for d in in_progress.deals if d.deal_id == DEAL_A)
    assert card_a.last_activity is not None
    # The audit stub returns the most recent audit event ts for DEAL_A.
    assert card_a.last_activity.startswith("20")


def test_pipeline_scoped_principal_only_sees_allowed_deal(service) -> None:
    ctx = PrincipalContext(
        principal_id=PRINCIPAL,
        client_id=CLIENT,
        deal_ids=frozenset({DEAL_A}),
    )
    resp = service.pipeline(ctx)
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    assert seen == {DEAL_A}


def test_pipeline_degraded_when_agents_down(service) -> None:
    from tests.dashboard.conftest import FailingAgents

    service.agents = FailingAgents()
    resp = service.pipeline(_ctx())
    assert "agents" in resp.degraded
    # Deals still render (from ingestion); just without run/signal.
    in_progress = next(c for c in resp.columns if c.status == "in_progress")
    card = next(d for d in in_progress.deals if d.deal_id == DEAL_A)
    assert card.latest_run_id is None
    assert card.ebitda_delta_pct is None


# --- Team filter (AGENTS_17 success criterion: dashboard filters by team) ---

TEAM_ID = "01HK153X0000000000000000T1"


def test_pipeline_filters_by_team(service) -> None:
    """A team_id filter restricts the pipeline to that team's deals."""
    resp = service.pipeline(_ctx(), team_id=TEAM_ID)
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    # The stub teams client returns [DEAL_A, DEAL_B] for TEAM_ID.
    assert seen == {DEAL_A, DEAL_B}


def test_pipeline_team_filter_excludes_other_deals(service) -> None:
    resp = service.pipeline(_ctx(), team_id=TEAM_ID)
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    # DEAL_C is not on the team, so it must not appear.
    assert DEAL_C not in seen


def test_pipeline_no_team_filter_returns_all_deals(service) -> None:
    resp = service.pipeline(_ctx(), team_id=None)
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    assert seen == {DEAL_A, DEAL_B, DEAL_C}


def test_pipeline_unknown_team_returns_empty(service) -> None:
    resp = service.pipeline(_ctx(), team_id="01HK153X0000000000000000ZZ")
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    assert seen == set()


def test_pipeline_degraded_when_teams_down(service, teams) -> None:
    """A teams fan-out failure degrades to the full pipeline (not an empty one)."""
    # Swap in a failing teams client; keep the rest of the stubs.
    from fany_dashboard.service import DashboardService

    from tests.dashboard.conftest import FailingTeams

    failing_service = DashboardService(
        ingestion=service.ingestion,
        agents=service.agents,
        audit=service.audit,
        output=service.output,
        teams=FailingTeams(),
        license_source=service.license_source,
    )
    resp = failing_service.pipeline(_ctx(), team_id=TEAM_ID)
    # Degraded flag includes "teams"; the pipeline still returns all deals.
    assert "teams" in resp.degraded
    seen = {d.deal_id for col in resp.columns for d in col.deals}
    assert seen == {DEAL_A, DEAL_B, DEAL_C}
