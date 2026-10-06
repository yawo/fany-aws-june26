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
OTHER_FUND = "01J0FUND0000000000000000F2"
HEADERS = {"X-Principal-Id": PRINCIPAL, "X-Client-Id": CLIENT}
SCOPE = {"fund_id": FUND}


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


def _seed_company(client: TestClient, fund_id: str = FUND) -> str:
    resp = client.post(
        "/portfolio/companies", headers=HEADERS, json={"fund_id": fund_id, "name": "Acme SAS"}
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def test_snapshot_writer_records_and_lists(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    resp = client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=SCOPE,
        json={"period": "2026-Q1", "adjusted_financials": _af("d0", 2_000_000, one_off=False)},
    )
    assert resp.status_code == 201
    snaps = client.get(f"/portfolio/{company_id}/snapshots", headers=HEADERS, params=SCOPE).json()[
        "snapshots"
    ]
    assert [s["period"] for s in snaps] == ["2026-Q1"]


def test_reupload_replaces_period(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    for ebitda in (2_000_000, 2_100_000):
        client.post(
            f"/portfolio/{company_id}/snapshot",
            headers=HEADERS,
            params=SCOPE,
            json={"period": "2026-Q1", "adjusted_financials": _af("d0", ebitda, one_off=False)},
        )
    snaps = client.get(f"/portfolio/{company_id}/snapshots", headers=HEADERS, params=SCOPE).json()[
        "snapshots"
    ]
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
            params=SCOPE,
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

    delta = client.get(f"/portfolio/{company_id}/delta", headers=HEADERS, params=SCOPE).json()
    assert any(m["name"] == "adjusted_ebitda" for m in delta["metric_deltas"])

    # Bill a full month AFTER registration: 1 company-month × EUR 800.
    bill = client.get(
        "/portfolio/billing", headers=HEADERS, params={"fund_id": FUND, "period": "2027-01"}
    ).json()
    assert bill["active_companies"] == 1
    assert bill["charge_cents"] == 80_000


def test_billing_prorates_registration_month(service) -> None:
    from fany_dashboard.portfolio import get_store

    client = _client(service)
    company_id = _seed_company(client)
    store = get_store()
    company = store.get_company(FUND, company_id)
    # Registered on the 16th of a 30-day month -> 15/30 of EUR 800.
    object.__setattr__(company, "registered_at", "2026-06-16T00:00:00+00:00")
    # REVIEW_OPUS_OCT H1: a company with only a manual (unverified) quarter is
    # not billed; the first engine-derived snapshot makes it billable.
    manual = {**_af("d-manual", 1_000_000.0, one_off=False), "status": "unverified"}
    store.record_snapshot(FUND, company_id, period="2026-Q1", adjusted_financials=manual)
    unbilled = client.get(
        "/portfolio/billing", headers=HEADERS, params={"fund_id": FUND, "period": "2026-06"}
    ).json()
    assert unbilled["charge_cents"] == 0 and unbilled["billable_companies"] == 0
    store.record_snapshot(
        FUND,
        company_id,
        period="2026-Q2",
        adjusted_financials=_af("d1", 1_000_000.0, one_off=False),
    )
    bill = client.get(
        "/portfolio/billing", headers=HEADERS, params={"fund_id": FUND, "period": "2026-06"}
    ).json()
    assert bill["company_months"] == 0.5
    assert bill["charge_cents"] == 40_000
    # Registered after the billed period -> no charge.
    early = client.get(
        "/portfolio/billing", headers=HEADERS, params={"fund_id": FUND, "period": "2026-05"}
    ).json()
    assert early["charge_cents"] == 0


def test_malformed_snapshot_rejected_at_write(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    resp = client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=SCOPE,
        json={"period": "2026-Q1", "adjusted_financials": {"foo": 1}},
    )
    assert resp.status_code == 422
    # The poisoned payload never landed: the grid still renders.
    grid = client.get("/portfolio/companies", headers=HEADERS, params={"fund_id": FUND})
    assert grid.status_code == 200


def test_cross_fund_access_denied(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    other = {"fund_id": OTHER_FUND}
    assert (
        client.get(f"/portfolio/{company_id}/snapshots", headers=HEADERS, params=other).status_code
        == 404
    )
    resp = client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=other,
        json={"period": "2026-Q1", "adjusted_financials": _af("d0", 1.0, one_off=False)},
    )
    assert resp.status_code == 404
    # Re-registering the id under another fund is refused, not a re-parent.
    resp = client.post(
        "/portfolio/companies",
        headers=HEADERS,
        json={"id": company_id, "fund_id": OTHER_FUND, "name": "Hijack"},
    )
    assert resp.status_code == 409


def test_sparkline_skips_periods_without_ebitda(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    af = _af("d0", 2_000_000, one_off=False)
    del af["adjusted"]["ebitda"]  # revenue-only quarter
    client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=SCOPE,
        json={"period": "2026-Q1", "adjusted_financials": af},
    )
    client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=SCOPE,
        json={"period": "2026-Q2", "adjusted_financials": _af("d1", 2_000_000, one_off=False)},
    )
    grid = client.get("/portfolio/companies", headers=HEADERS, params={"fund_id": FUND}).json()
    (row,) = grid["companies"]
    assert [p["period"] for p in row["sparkline"]] == ["2026-Q2"]


def test_delta_needs_two_snapshots(service) -> None:
    client = _client(service)
    company_id = _seed_company(client)
    client.post(
        f"/portfolio/{company_id}/snapshot",
        headers=HEADERS,
        params=SCOPE,
        json={"period": "2026-Q1", "adjusted_financials": _af("d0", 2_000_000, one_off=False)},
    )
    assert (
        client.get(f"/portfolio/{company_id}/delta", headers=HEADERS, params=SCOPE).status_code
        == 404
    )
