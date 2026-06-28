"""API contract: POST /models/dcf, /models/lbo; GET /models/{run_id}/excel (AGENTS_07)."""

from __future__ import annotations

import io

from fany_models.api import create_app
from fastapi.testclient import TestClient
from openpyxl import load_workbook


def _client(models_runner) -> TestClient:
    return TestClient(create_app(runner=models_runner))


def test_post_dcf_returns_result_with_snapshot(models_runner) -> None:
    client = _client(models_runner)
    resp = client.post("/models/dcf?deal_id=01J0DEAL000000000000000001", json={})
    assert resp.status_code == 201
    body = resp.json()
    assert body["deal_id"] == "01J0DEAL000000000000000001"
    assert body["equity_value"] > 0
    assert body["snapshot_version"].startswith("v")
    assert len(body["scenarios"]) == 3
    assert body["assumptions"]["assumptions"]


def test_get_excel_returns_xlsx_with_four_sheets(models_runner) -> None:
    client = _client(models_runner)
    r = client.post("/models/dcf?deal_id=01J0DEAL000000000000000001", json={})
    run_id = r.json()["run_id"]
    xl = client.get(f"/models/{run_id}/excel")
    assert xl.status_code == 200
    assert xl.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    wb = load_workbook(io.BytesIO(xl.content))
    assert wb.sheetnames == ["Assumptions", "DCF", "Scenarios", "LBO"]


def test_post_lbo_returns_irr_moic(models_runner) -> None:
    client = _client(models_runner)
    resp = client.post("/models/lbo?deal_id=01J0DEAL000000000000000001", json={})
    assert resp.status_code == 201
    body = resp.json()
    assert "irr" in body
    assert "moic" in body
    assert len(body["scenarios"]) == 3
    # sources = uses
    su = body["sources_uses"]
    assert abs(su["total_sources"] - su["total_uses"]) < 1e-6


def test_get_excel_unknown_run_404(models_runner) -> None:
    client = _client(models_runner)
    resp = client.get("/models/01J0NONEXISTENT000000000000/excel")
    assert resp.status_code == 404


def test_health_endpoints(models_runner) -> None:
    client = _client(models_runner)
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_post_dcf_with_inline_adjusted_financials(models_runner, adjusted_financials) -> None:
    client = _client(models_runner)
    resp = client.post(
        "/models/dcf?deal_id=01J0DEAL000000000000000001",
        json={"adjusted_financials": adjusted_financials.model_dump(mode="json")},
    )
    assert resp.status_code == 201
    assert resp.json()["equity_value"] > 0
