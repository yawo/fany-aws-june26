"""Dashboard summary hero stats (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, PRINCIPAL


def _ctx() -> PrincipalContext:
    return PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)


def test_summary_counts_deals_by_status(service) -> None:
    resp = service.summary(_ctx())
    assert resp.principal_id == PRINCIPAL
    assert resp.deals_total == 3
    # DEAL_A in_progress, DEAL_B completed, DEAL_C pending
    assert resp.active == 2  # pending + in_progress
    assert resp.completed == 1
    assert resp.credits_used == 3
    assert resp.credits_remaining == 7  # 10 included - 3 used
    assert resp.license_tier == "professional"
    assert resp.degraded == []


def test_summary_surfaces_degraded_when_ingestion_down(service, ingestion) -> None:
    from tests.dashboard.conftest import FailingIngestion

    service.ingestion = FailingIngestion()
    resp = service.summary(_ctx())
    assert resp.degraded == ["ingestion"]
    assert resp.deals_total == 0  # no deals from a failed fan-out
    assert resp.credits_remaining == 10  # included unchanged
