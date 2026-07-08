"""Portfolio monitoring: recurring snapshots + delta + drift (AGENTS_27).

A portfolio company is a drip-fed data room: each quarter's upload re-uses the
AGENTS_23 delta engine. The gate: a v0 baseline + two quarterly uploads renders
a grid with an EBITDA sparkline, produces delta memos, bills per company-month,
and a recurring "one-off" raises a drift flag on the second quarter.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.dashboard.conftest import CLIENT, PRINCIPAL

FUND = "01J0FUND0000000000000000F1"
HEADERS = {"X-Principal-Id": PRINCIPAL, "X-Client-Id": CLIENT}


def _client(service) -> TestClient:
    from fany_dashboard import create_app

    return TestClient(create_app(service=service))


@pytest.fixture(autouse=True)
def _reset_store():
    from fany_dashboard.portfolio import get_store

    store = get_store()
    store._companies.clear()
    store._snapshots.clear()
    yield


def _af(deal_id: str, ebitda: float, *, one_off: bool) -> dict[str, Any]:
    """An AdjustedFinancials payload, optionally with a claimed one-off add-back."""
    adjustments = []
    if one_off:
        adjustments.append(
            {
                "deal_id": deal_id,
                "line_item_ulid": "01J0LI0000000000000000RES",
                "delta_amount": 500_000.0,
                "rationale": "One-off restructuring cost added back",
                "confidence": 0.7,
                "rule_id": "CFI-RESTR-01",
            }
        )
    return {
        "deal_id": deal_id,
        "run_id": f"run-{deal_id}",
        "reported": {"deal_id": deal_id, "ebitda": ebitda, "revenue": 10_000_000.0},
        "adjusted": {"deal_id": deal_id, "ebitda": ebitda + 100_000, "revenue": 10_000_000.0},
        "adjustments": adjustments,
        "flags": [],
        "confidence": 0.8,
    }


def _seed_company(client: TestClient) -> str:
    resp = client.post(
        "/portfolio/companies", headers=HEADERS, json={"fund_id": FUND, "name": "Acme SAS"}
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_snapshot_writer_records_and_lists(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    resp = client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        json={"period": "2026-Q1", "adjusted_financials": _af("d0", 2_000_000, one_off=False)},
    )
    assert resp.status_code == 201
    snaps = client.get(f"/portfolio/{company_id}/snapshots", headers=HEADERS).json()["snapshots"]
    assert [s["period"] for s in snaps] == ["2026-Q1"]


def test_reupload_replaces_period(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    for ebitda in (2_000_000, 2_100_000):
        client.post(
            f"/portfolio/{company_id}/snapshot",
            headers=HEADERS,
            json={"period": "2026-Q1", "adjusted_financials": _af("d0", ebitda, one_off=False)},
        )
    snaps = client.get(f"/portfolio/{company_id}/snapshots", headers=HEADERS).json()["snapshots"]
    assert len(snaps) == 1  # replaced, not duplicated


def test_grid_delta_drift_and_billing(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    # v0 baseline (no one-off), then two quarters each carrying the same "one-off".
    periods = [
        ("2026-Q1", 2_000_000, False),
        ("2026-Q2", 1_800_000, True),
        ("2026-Q3", 1_600_000, True),
    ]
    for period, ebitda, one_off in periods:
        client.post(
            f"/portfolio/{company_id}/snapshot",
            headers=HEADERS,
            json={
                "period": period,
                "adjusted_financials": _af(f"d-{period}", ebitda, one_off=one_off),
            },
        )

    grid = client.get("/portfolio/companies", headers=HEADERS, params={"fund_id": FUND}).json()
    (row,) = grid["companies"]
    # EBITDA sparkline across the three quarters (adjusted = reported + 100k).
    assert [p["adjusted_ebitda"] for p in row["sparkline"]] == [2_100_000, 1_900_000, 1_700_000]
    # A one-off appearing in Q2 and Q3 is no longer a one-off -> drift flag.
    assert row["drift_flags"] and row["drift_flags"][0]["kind"] == "recurring_one_off"
    assert row["drift_flags"][0]["quarters"] == 2
    # Latest delta memo is Q2 -> Q3.
    assert row["latest_delta"]["from_version"] == 2

    delta = client.get(f"/portfolio/{company_id}/delta", headers=HEADERS).json()
    assert any(m["name"] == "adjusted_ebitda" for m in delta["metric_deltas"])

    bill = client.get("/portfolio/billing", headers=HEADERS, params={"fund_id": FUND}).json()
    assert bill["active_companies"] == 1
    assert bill["charge_cents"] == 80_000  # 1 company-month × EUR 800


def test_delta_needs_two_snapshots(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        json={"period": "2026-Q1", "adjusted_financials": _af("d0", 2_000_000, one_off=False)},
    )
    assert client.get(f"/portfolio/{company_id}/delta", headers=HEADERS).status_code == 404
