"""Dashboard recent analyses (AGENTS_12)."""

from __future__ import annotations

from fany_dashboard.service import PrincipalContext

from tests.dashboard.conftest import CLIENT, DEAL_B, PRINCIPAL


def _ctx() -> PrincipalContext:
    return PrincipalContext(principal_id=PRINCIPAL, client_id=CLIENT)


def test_recent_analyses_ordered_by_finished_at_desc(service) -> None:
    resp = service.recent_analyses(_ctx(), limit=10)
    assert len(resp.analyses) == 2
    # RUN_B finished later (65 min ago) than RUN_A (95 min ago).
    assert resp.analyses[0].run_id == "01J0RUN00000000000000000RB"
    assert resp.analyses[1].run_id == "01J0RUN00000000000000000RA"


def test_recent_analyses_has_signal_and_one_page_url(service, output) -> None:
    resp = service.recent_analyses(_ctx(), limit=10)
    first = resp.analyses[0]
    assert first.signal is not None
    assert first.one_page_pdf_url == f"/output/{first.deal_id}/one_page.pdf"
    assert first.deal_id in output.calls


def test_recent_analyses_limits_results(service) -> None:
    resp = service.recent_analyses(_ctx(), limit=1)
    assert len(resp.analyses) == 1


def test_recent_analyses_scoped_to_principal(service) -> None:
    ctx = PrincipalContext(
        principal_id=PRINCIPAL,
        client_id=CLIENT,
        deal_ids=frozenset({DEAL_B}),
    )
    resp = service.recent_analyses(ctx, limit=10)
    assert {a.deal_id for a in resp.analyses} == {DEAL_B}


def test_recent_analyses_degraded_when_output_fails(service, output) -> None:
    output.fail_deals.add(DEAL_B)
    resp = service.recent_analyses(_ctx(), limit=10)
    assert "output" in resp.degraded
    # The analysis still renders, just without a one-page URL.
    flagged = next(a for a in resp.analyses if a.deal_id == DEAL_B)
    assert flagged.one_page_pdf_url is None
