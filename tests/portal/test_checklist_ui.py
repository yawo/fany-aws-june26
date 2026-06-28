"""Analyst marks a document type as 'requested' in portal -> reflected in
AGENTS_01 coverage endpoint (AGENTS_10 checklist UI)."""

from __future__ import annotations

from tests.portal.conftest import DEAL, auth_headers, token_for


def test_set_checklist_then_patch_requested(bff) -> None:
    token = token_for(bff)
    created = bff.post(
        f"/bff/documents/{DEAL}/checklist",
        json={"types": ["annual_report", "interim"]},
        headers=auth_headers(token),
    )
    assert created.status_code == 201, created.text
    rows = created.json()["checklist"]
    kinds = {r["kind"] for r in rows}
    assert {"annual_report", "interim"} <= kinds

    patched = bff.patch(
        f"/bff/documents/{DEAL}/checklist/interim",
        json={"status": "requested"},
        headers=auth_headers(token),
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "requested"


def test_coverage_reflects_checklist(bff) -> None:
    token = token_for(bff)
    cov = bff.get(f"/bff/documents/{DEAL}/coverage", headers=auth_headers(token))
    assert cov.status_code == 200, cov.text
    body = cov.json()
    assert body["deal_id"] == DEAL
    assert "analysed" in body and "missing" in body and "requested" in body
    assert "counts" in body


def test_checklist_requires_auth(bff) -> None:
    resp = bff.post(f"/bff/documents/{DEAL}/checklist", json={"types": ["interim"]})
    assert resp.status_code == 401


def test_cross_deal_checklist_403(bff) -> None:
    token = token_for(bff, deal_ids=[DEAL])
    resp = bff.post(
        "/bff/documents/01J0OTHER00000000000000000/checklist",
        json={"types": ["interim"]},
        headers=auth_headers(token),
    )
    assert resp.status_code == 403
