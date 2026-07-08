"""Unit economics: quote + gross margin + margin guard (AGENTS_28)."""

from __future__ import annotations

import pytest
from fany_config import (
    QUOTE_MAX_CENTS,
    QUOTE_MIN_CENTS,
    SCREENING_PRICE_CENTS,
    gross_margin_pct,
    margin_guard_breached,
    quote_cents,
    usd_to_eur_cents,
)


@pytest.mark.parametrize(
    "band, docs, depth, expected",
    [
        # Cheapest scope clamps to the published floor (EUR 4,500).
        ("<10m", 0, "screening", QUOTE_MIN_CENTS),
        # Mid-band standard full deal: 900k + 12*20k = 1,140,000.
        ("10-50m", 12, "standard", 1_140_000),
        # Deep large-cap clamps to the published ceiling (EUR 38,000).
        (">250m", 40, "deep", QUOTE_MAX_CENTS),
    ],
)
def test_quote_over_published_band(band, docs, depth, expected) -> None:
    assert quote_cents(band, docs, depth) == expected


def test_quote_always_within_band() -> None:
    for band in ("<10m", "10-50m", "50-250m", ">250m"):
        for depth in ("screening", "standard", "deep"):
            q = quote_cents(band, 30, depth)
            assert QUOTE_MIN_CENTS <= q <= QUOTE_MAX_CENTS


def test_quote_rejects_unknown_band_or_depth() -> None:
    with pytest.raises(ValueError):
        quote_cents("mega", 1, "standard")
    with pytest.raises(ValueError):
        quote_cents("<10m", 1, "surface")


def test_gross_margin_and_guard() -> None:
    # Screening priced EUR 750; ~EUR 40 of LLM spend -> ~95% margin.
    cost_cents = usd_to_eur_cents(43.2)  # ~EUR 40
    margin = gross_margin_pct(SCREENING_PRICE_CENTS, cost_cents)
    assert 0.9 < margin < 1.0
    # A healthy run does not breach a 30%-of-price guard...
    assert not margin_guard_breached(cost_cents, SCREENING_PRICE_CENTS, 0.3)
    # ...but an artificially low threshold does (the underpriced/runaway alert).
    assert margin_guard_breached(cost_cents, SCREENING_PRICE_CENTS, 0.01)


def test_margin_zero_price_is_safe() -> None:
    assert gross_margin_pct(0, 100) == 0.0
    assert not margin_guard_breached(100, 0, 0.5)
