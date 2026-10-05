"""Unit economics: pricing quote + gross-margin policy (AGENTS_28).

Two pure tools the CFO/founder conversation needs:

- :func:`quote_cents` — the PRD sells full FDD at EUR 4,500–38,000 *scoped by
  target size, doc volume, depth*. This is that scoping as a deterministic
  function, so a quote is a sales tool with no Stripe dependency.
- :func:`gross_margin_pct` / :func:`margin_guard_breached` — turn a run's LLM
  spend (USD, from the cost tracker) into "gross margin per deal: 94%" and a
  guard that fires when a run's cost eats too much of its price (a runaway
  prompt or an underpriced scope — both silent and compounding without this).
"""

from __future__ import annotations

from fany_config.screening import SCREENING_PRICE_CENTS

# The PRD's published full-FDD band (EUR 4,500–38,000). Quotes clamp here so a
# scoping mistake can't produce a number outside what the plan will honour.
QUOTE_MIN_CENTS = 450_000
QUOTE_MAX_CENTS = 3_800_000

#: EUR base price by target revenue band (before doc volume + depth).
_BAND_BASE_CENTS = {
    "<10m": 450_000,
    "10-50m": 900_000,
    "50-250m": 1_800_000,
    ">250m": 3_000_000,
}
#: Depth multiplier — a screening scan is cheaper than deep FDD.
_DEPTH_MULT = {"screening": 0.4, "standard": 1.0, "deep": 1.6}
#: Marginal price per document in the data room (EUR 200).
_PER_DOC_CENTS = 20_000

# 1 EUR ~ this many USD. LLM rate cards are USD; prices are EUR, so margin must
# convert. ponytail: single FX constant — a live FX feed if the rate moves
# enough to matter, but for a margin headline a fixed rate is the calibration knob.
USD_PER_EUR = 1.08


def quote_cents(revenue_band: str, doc_count: int, depth: str = "standard") -> int:
    """Deterministic price (EUR cents) for a scoped engagement.

    ``revenue_band`` in ``_BAND_BASE_CENTS``; ``depth`` in ``_DEPTH_MULT``.
    Clamped to the PRD's published band.
    """
    if revenue_band not in _BAND_BASE_CENTS:
        raise ValueError(
            f"unknown revenue_band {revenue_band!r}; expected {list(_BAND_BASE_CENTS)}"
        )
    if depth not in _DEPTH_MULT:
        raise ValueError(f"unknown depth {depth!r}; expected {list(_DEPTH_MULT)}")
    base = _BAND_BASE_CENTS[revenue_band] + _PER_DOC_CENTS * max(doc_count, 0)
    priced = round(base * _DEPTH_MULT[depth])
    return max(QUOTE_MIN_CENTS, min(priced, QUOTE_MAX_CENTS))


#: Reference scope for the "full" product's margin headline: mid-band deal,
#: typical doc volume, standard depth. The margin guard (billing) and the
#: unit-economics stats (agents) must price against the SAME reference or
#: they silently disagree about margin breaches — hence one named home here.
_REFERENCE_FULL_SCOPE = ("10-50m", 12, "standard")


def reference_price_cents(product: str) -> int:
    """EUR cents a run of ``product`` counts against in margin math.

    Raises ``ValueError`` for a product with no run price (callers decide
    whether that means "no margin line" or a hard error).
    """
    if product == "screening":
        return SCREENING_PRICE_CENTS
    if product == "full":
        return quote_cents(*_REFERENCE_FULL_SCOPE)
    raise ValueError(f"no reference price for product {product!r}")


def usd_to_eur_cents(cost_usd: float) -> int:
    """Convert a USD cost to EUR cents at :data:`USD_PER_EUR`."""
    return round(cost_usd / USD_PER_EUR * 100)


def gross_margin_pct(price_cents: int, cost_cents: int) -> float:
    """``1 - cost/price`` in [.., 1], rounded to 4dp; 0 when price is 0."""
    if price_cents <= 0:
        return 0.0
    return round(1 - cost_cents / price_cents, 4)


def margin_guard_breached(cost_cents: int, price_cents: int, max_cost_fraction: float) -> bool:
    """True when a run's cost exceeds ``max_cost_fraction`` of its price.

    Catches both runaway prompts (cost spikes) and underpriced deal scopes
    (price too low) — the alert the admin panel raises.
    """
    return price_cents > 0 and cost_cents > max_cost_fraction * price_cents


__all__ = [
    "QUOTE_MAX_CENTS",
    "QUOTE_MIN_CENTS",
    "SCREENING_PRICE_CENTS",
    "USD_PER_EUR",
    "gross_margin_pct",
    "margin_guard_breached",
    "quote_cents",
    "reference_price_cents",
    "usd_to_eur_cents",
]
