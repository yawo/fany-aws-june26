"""AGENTS_24: the BFF refuses DCF/LBO for a screening deal.

Screening is a red-flag scan, not a valuation — ``ScreeningPolicy.
run_financial_models`` is enforced where the user triggers a model, reading the
deal's mode from the agents version log.
"""

from __future__ import annotations

from tests.portal.conftest import DEAL, SCREENING_DEAL, auth_headers, token_for


def test_dcf_allowed_for_full_deal(bff) -> None:
    tok = token_for(bff, deal_ids=[DEAL])
    r = bff.post("/bff/models/dcf", params={"deal_id": DEAL}, headers=auth_headers(tok))
    assert r.status_code == 201


def test_dcf_refused_for_screening_deal(bff) -> None:
    tok = token_for(bff, deal_ids=[SCREENING_DEAL])
    r = bff.post("/bff/models/dcf", params={"deal_id": SCREENING_DEAL}, headers=auth_headers(tok))
    assert r.status_code == 409
    assert "upgrade to full" in r.json()["detail"].lower()


def test_lbo_refused_for_screening_deal(bff) -> None:
    tok = token_for(bff, deal_ids=[SCREENING_DEAL])
    r = bff.post("/bff/models/lbo", params={"deal_id": SCREENING_DEAL}, headers=auth_headers(tok))
    assert r.status_code == 409
