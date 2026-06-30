"""Dashboard principal scoping (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, DEAL_A, PRINCIPAL


def test_scoped_principal_sees_only_allowed_deal_everywhere(service) -> None:
    ctx = PrincipalContext(
        principal_id=PRINCIPAL,
        client_id=CLIENT,
        deal_ids=frozenset({DEAL_A}),
    )
    summary = service.summary(ctx)
    assert summary.deals_total == 1
    pipeline = service.pipeline(ctx)
    seen = {d.deal_id for col in pipeline.columns for d in col.deals}
    assert seen == {DEAL_A}
    recent = service.recent_analyses(ctx, limit=10)
    assert {a.deal_id for a in recent.analyses} == {DEAL_A}
    usage = service.usage(ctx)
    assert usage.deals_this_quarter == 1


def test_unscoped_principal_sees_all_client_deals(service) -> None:
    ctx = PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)
    summary = service.summary(ctx)
    assert summary.deals_total == 3
