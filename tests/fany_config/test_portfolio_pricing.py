"""Portfolio-monitoring pricing (AGENTS_27)."""

from __future__ import annotations

from fany_config import (
    PORTFOLIO_MONITORING_PRICE_CENTS,
    monitoring_charge_cents,
    prorate_month,
)


def test_full_month_is_one() -> None:
    assert prorate_month(30, 30) == 1.0
    assert prorate_month(31, 30) == 1.0  # capped, never over-bills


def test_partial_and_zero_month() -> None:
    assert prorate_month(15, 30) == 0.5
    assert prorate_month(0, 30) == 0.0
    assert prorate_month(10, 0) == 0.0  # guard against division by zero


def test_charge_is_price_times_company_months() -> None:
    assert monitoring_charge_cents(1.0) == PORTFOLIO_MONITORING_PRICE_CENTS
    assert monitoring_charge_cents(2.0) == 2 * PORTFOLIO_MONITORING_PRICE_CENTS
    assert monitoring_charge_cents(1.5) == round(1.5 * PORTFOLIO_MONITORING_PRICE_CENTS)
