"""Dashboard usage / credit consumption (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, PRINCIPAL


def _ctx() -> PrincipalContext:
    return PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)


def test_usage_counts_distinct_deals_this_quarter(service) -> None:
    resp = service.usage(_ctx())
    assert resp.license_tier == "professional"
    assert resp.deals_included == 10
    # Both fixture runs finished within the current quarter.
    assert resp.deals_this_quarter == 2
    assert resp.credits_used == 2
    assert resp.credits_remaining == 8
    assert resp.overage_deals == 0


def test_usage_flags_overage_when_included_exceeded(service, license_source) -> None:
    # Lower the allowance so the 2 deals this quarter exceed it.
    license_source._deals_included = 1  # type: ignore[attr-defined]
    resp = service.usage(_ctx())
    assert resp.deals_included == 1
    assert resp.deals_this_quarter == 2
    assert resp.overage_deals == 1
    assert resp.credits_remaining == 0


def test_usage_scoped_to_principal(service) -> None:
    from tests.dashboard.conftest import DEAL_B

    ctx = PrincipalContext(
        principal_id=PRINCIPAL,
        client_id=CLIENT,
        deal_ids=frozenset({DEAL_B}),
    )
    resp = service.usage(ctx)
    assert resp.deals_this_quarter == 1  # only DEAL_B's run
