"""Org-scoped vendor recall (AGENTS_29 — renewal stickiness).

Gate: re-screening a fingerprint-matched target surfaces the prior analysis
for the same org, and never across orgs.
"""

from __future__ import annotations

import pytest
from fany_ingestion import create_app
from fany_ingestion.vendor_recall import fingerprint, get_index
from fastapi.testclient import TestClient

ORG_A = "01J0ORG00000000000000000A"
ORG_B = "01J0ORG00000000000000000B"


@pytest.fixture(autouse=True)
def _reset_index():
    get_index()._by_org.clear()
    yield


def _client() -> TestClient:
    return TestClient(create_app())


def test_fingerprint_ignores_legal_form_and_case() -> None:
    assert fingerprint("Acme SAS") == fingerprint("acme s.a.s.")
    assert fingerprint("Acme SAS") == fingerprint("ACME")
    assert fingerprint("Acme") != fingerprint("Beta")


def test_recall_surfaces_prior_deal_same_org() -> None:
    client = _client()
    # First screen of the target: no prior, register deal-1.
    r1 = client.post(f"/recall/{ORG_A}", json={"target_name": "Acme SAS", "deal_id": "deal-1"})
    assert r1.json()["prior_deal_ids"] == []
    # Re-screen the same target (legal form differs): prior surfaces.
    r2 = client.post(f"/recall/{ORG_A}", json={"target_name": "acme", "deal_id": "deal-2"})
    assert r2.json()["prior_deal_ids"] == ["deal-1"]


def test_recall_never_crosses_orgs() -> None:
    client = _client()
    client.post(f"/recall/{ORG_A}", json={"target_name": "Acme SAS", "deal_id": "deal-1"})
    # Org B screening the same target sees nothing from org A.
    r = client.post(f"/recall/{ORG_B}", json={"target_name": "Acme SAS", "deal_id": "deal-9"})
    assert r.json()["prior_deal_ids"] == []


def test_recall_requires_target_name() -> None:
    assert _client().post(f"/recall/{ORG_A}", json={"deal_id": "d"}).status_code == 422
