"""Portfolio-monitoring pricing (AGENTS_27 — the ARR product).

The PRD's recurring-revenue line: EUR 800 per portfolio company per month,
billed prorated per company-month. This is the pure pricing policy — the
single place that answers "what does a month of monitoring cost?" — so the
dashboard grid and the billing service agree without duplicating the number.

Stripe SKU creation stays in the billing service (infra-bound); the charge
maths is a pure function so it is testable without a live Stripe.
"""

from __future__ import annotations

PORTFOLIO_MONITORING_PRICE_CENTS = 80_000
"""EUR 800 / portfolio company / month (PRD year-2 recurring line)."""


def prorate_month(active_days: int, days_in_month: int) -> float:
    """Fraction of a month a company was monitored, in [0, 1].

    A company added mid-quarter bills for the days it was actually monitored;
    a full month is 1.0. Capped at 1.0 so a stale ``active_days`` never
    over-bills.
    """
    if days_in_month <= 0:
        return 0.0
    return round(min(max(active_days, 0), days_in_month) / days_in_month, 4)


def monitoring_charge_cents(company_months: float) -> int:
    """Charge in cents for a number of (prorated) company-months.

    ``company_months`` is the sum of :func:`prorate_month` across the fund's
    monitored companies for the period. Pure function of state, so recomputing
    a period's bill is idempotent — the billing service turns it into a Stripe
    line item.
    """
    return round(PORTFOLIO_MONITORING_PRICE_CENTS * company_months)


__all__ = [
    "PORTFOLIO_MONITORING_PRICE_CENTS",
    "monitoring_charge_cents",
    "prorate_month",
]
