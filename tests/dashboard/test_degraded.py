"""Dashboard degrades gracefully on partial upstream outages (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, PRINCIPAL


def _ctx() -> PrincipalContext:
    return PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)


def test_summary_no_500_when_all_upstreams_down(service, ingestion, agents, audit, output) -> None:
    from tests.dashboard.conftest import FailingAgents, FailingIngestion

    service.ingestion = FailingIngestion()
    service.agents = FailingAgents()
    # summary only fans out to ingestion + license_source.
    resp = service.summary(_ctx())
    assert resp.degraded == ["ingestion"]
    assert resp.license_tier == "professional"  # license_source still works


def test_pipeline_renders_partial_when_audit_down(service, audit) -> None:
    # Replace audit with a client that raises on every call.
    class FailingAudit:
        def events(self, *, deal_id: str, limit: int = 1):
            raise RuntimeError("audit unavailable")

    service.audit = FailingAudit()  # type: ignore[assignment]
    resp = service.pipeline(_ctx())
    assert "audit" in resp.degraded
    # Cards still render; last_activity falls back to the run timestamp.
    in_progress = next(c for c in resp.columns if c.status == "in_progress")
    assert in_progress.deals  # not empty
    card = in_progress.deals[0]
    # Falls back to the latest run's finished_at/started_at.
    assert card.last_activity is not None
