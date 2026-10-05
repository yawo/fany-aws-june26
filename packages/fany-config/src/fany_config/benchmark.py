"""Benchmark intelligence contract (AGENTS_25 — "Show Me the Moat").

The proprietary adjustment dataset is Fany's primary moat, but as designed it is
invisible until year three. Surface it from deal one: next to a lease add-back,
show *"typical for sector: 8-14% of EBITDA (n=23) — this target: 19%"*.

Anonymisation is structural, not a filter: a benchmark observation only ever
carries ``sector``/``size_band``/``geography`` — there is no field for a company
name, so a name cannot leak through a benchmark endpoint. And honesty about
small samples is enforced: ``n < MIN_CORPUS`` returns ``insufficient=True`` with
no fabricated percentiles.
"""

from __future__ import annotations

from enum import StrEnum
from statistics import quantiles
from typing import Any

from pydantic import BaseModel, Field

MIN_CORPUS = 5
"""Below this n, never show statistical confidence to a numerate buyer."""


class BenchmarkSource(StrEnum):
    """Where a benchmark observation came from (cold-start honesty)."""

    PUBLIC = "public"  # Wirecard, SEC-restatement mid-caps, Euronext IFRS filers.
    ENGAGEMENT = "engagement"  # Anonymised client deals.


class BenchmarkKey(BaseModel):
    """Bucket an observation lands in. No company-identifying fields — by design."""

    adjustment_type: str
    sector: str
    size_band: str

    def as_tuple(self) -> tuple[str, str, str]:
        return (self.adjustment_type, self.sector, self.size_band)


class BenchmarkDistribution(BaseModel):
    """Distribution of adjustment intensity for one bucket."""

    key: BenchmarkKey
    n: int
    insufficient: bool = Field(
        default=False, description="True when n < MIN_CORPUS: no reliable percentiles."
    )
    p25: float | None = None
    p50: float | None = None
    p75: float | None = None
    source_mix: dict[str, int] = Field(
        default_factory=dict, description="Count by source (public vs engagement)."
    )


def distribution(
    key: BenchmarkKey, values: list[float], source_mix: dict[str, int]
) -> BenchmarkDistribution:
    """Compute p25/p50/p75 for a bucket, or flag it as an insufficient corpus."""
    n = len(values)
    if n < MIN_CORPUS:
        return BenchmarkDistribution(key=key, n=n, insufficient=True, source_mix=source_mix)
    # quantiles(method="inclusive") gives cut points that include the extremes,
    # so p25/p50/p75 land at the expected positions for small-but-valid samples.
    q = quantiles(values, n=4, method="inclusive")
    return BenchmarkDistribution(key=key, n=n, p25=q[0], p50=q[1], p75=q[2], source_mix=source_mix)


def percentile_rank(values: list[float], target: float) -> float:
    """Fraction of the corpus at or below ``target`` (0..100). Empty corpus -> 0."""
    if not values:
        return 0.0
    at_or_below = sum(1 for v in values if v <= target)
    return round(100.0 * at_or_below / len(values), 1)


def benchmark_observations(
    adjustments: list[dict[str, Any]],
    *,
    reported_ebitda: float | None,
    sector: str,
    size_band: str,
) -> list[tuple[BenchmarkKey, float]]:
    """Derive corpus observations from a completed analysis (AGENTS_25).

    One observation per adjustment: its intensity as a percentage of reported
    EBITDA, bucketed by ``(adjustment_type, sector, size_band)``. Only bucketing
    dimensions travel — no company identity — so the write is anonymous by
    construction. Returns nothing when EBITDA is unknown/zero (no meaningful
    intensity) so we never record a divide-by-zero artefact.
    """
    if not reported_ebitda:
        return []
    out: list[tuple[BenchmarkKey, float]] = []
    for adj in adjustments:
        adj_type = adj.get("rule_id") or adj.get("agent_name") or "unclassified"
        delta = adj.get("delta_amount")
        if delta is None:
            continue
        intensity = round(abs(float(delta)) / abs(reported_ebitda) * 100.0, 3)
        out.append(
            (
                BenchmarkKey(adjustment_type=str(adj_type), sector=sector, size_band=size_band),
                intensity,
            )
        )
    return out


__all__ = [
    "MIN_CORPUS",
    "BenchmarkDistribution",
    "BenchmarkKey",
    "BenchmarkSource",
    "benchmark_observations",
    "distribution",
    "percentile_rank",
]
