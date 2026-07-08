"""Unit-economics stats endpoint (AGENTS_28).

The gate: admin metrics show cost-per-run and gross margin per product line.
The tracker is seeded directly (specialists are stubbed in hermetic tests, so a
run records no real spend); the endpoint's job is the aggregation + margin math.
"""

from __future__ import annotations

from fany_agents import create_app
from fastapi.testclient import TestClient


def _seed(tracker, *, run_id, product, in_tok, out_tok) -> None:
    tracker.record(
        "judgment",
        input_tokens=in_tok,
        output_tokens=out_tok,
        latency_ms=1,
        model="m",
        run_id=run_id,
        deal_id=f"deal-{run_id}",
        org_id="org-1",
        product=product,
    )


def test_unit_economics_reports_margin_per_product(runner) -> None:
    client = TestClient(create_app(runner=runner))
    tracker = client.app.state.cost_tracker
    # Two screening runs and one full run, with attributed spend.
    _seed(tracker, run_id="s1", product="screening", in_tok=1000, out_tok=200)
    _seed(tracker, run_id="s2", product="screening", in_tok=1200, out_tok=250)
    _seed(tracker, run_id="f1", product="full", in_tok=50_000, out_tok=8_000)

    body = client.get("/stats/unit-economics").json()
    products = body["products"]
    assert products["screening"]["runs"] == 2
    assert products["full"]["runs"] == 1
    # Screening (EUR 750) is comfortably high-margin against a few cents of spend.
    assert products["screening"]["price_eur_cents"] == 75_000
    assert products["screening"]["gross_margin_pct"] > 0.9
    # Per-run and per-org rollups are present.
    assert set(body["cost_by_run_eur_cents"]) == {"s1", "s2", "f1"}
    assert body["spend_by_org_eur_cents"]["org-1"] > 0
    assert body["reference_full_price_eur_cents"] > 0
