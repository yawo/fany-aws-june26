"""PATCH /documents/{deal_id}/checklist/{type} → coverage reflects it."""

from __future__ import annotations

from fany_ingestion import create_app
from fastapi.testclient import TestClient


def test_patch_checklist_to_requested(registry) -> None:
    deal = registry.create_deal(client_id="client-1")
    registry.set_checklist(deal.ulid, ["annual_report", "interim"])
    client = TestClient(create_app(registry=registry))

    r = client.patch(
        f"/documents/{deal.ulid}/checklist/annual_report",
        json={"status": "requested"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "requested"

    cov = client.get(f"/documents/{deal.ulid}/coverage").json()
    assert any(x["kind"] == "annual_report" for x in cov["requested"])
    assert all(x["kind"] != "annual_report" for x in cov["missing"])


def test_patch_rejects_unknown_status(registry) -> None:
    deal = registry.create_deal(client_id="client-1")
    registry.set_checklist(deal.ulid, ["interim"])
    client = TestClient(create_app(registry=registry))
    r = client.patch(
        f"/documents/{deal.ulid}/checklist/interim",
        json={"status": "bogus"},
    )
    assert r.status_code == 400
