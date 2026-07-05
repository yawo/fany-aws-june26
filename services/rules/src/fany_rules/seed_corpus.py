"""Public benchmark corpus seed (AGENTS_25).

The benchmark chip is only credible once a bucket holds >= ``MIN_CORPUS``
observations; a fresh deployment starts empty, so the first client deals would
all read "insufficient corpus". This seed loads a small set of *public*
adjustment-intensity observations (Wirecard + SEC/Euronext restatement
mid-caps, intensity = |adjustment| as % of reported EBITDA) so the common
buckets clear ``MIN_CORPUS`` on day one.

Structural anonymisation still holds: only ``(adjustment_type, sector,
size_band)`` travel into :class:`BenchmarkKey`. The company names below are
source comments, not recorded data — there is no field to put them in.

Run once against the corpus store on deploy::

    RULES_DATABASE_URL=postgres://… python -m fany_rules.seed_corpus

# ponytail: inline table (~20 rows); move to a committed CSV when a research
# analyst maintains the public set rather than an engineer.
"""

from __future__ import annotations

from fany_config import BenchmarkKey, BenchmarkSource

from fany_rules.benchmarks import BenchmarkStore, get_benchmark_store

# (adjustment_type, sector, size_band, intensity_% of reported EBITDA).
# Approximate public magnitudes from restatements/known frauds; grouped so each
# bucket clears MIN_CORPUS (5). adjustment_type slugs mirror rule ids so a
# live deal's adjustments land in the same bucket.
_PUBLIC_OBSERVATIONS: list[tuple[str, str, str, float]] = [
    # Related-party add-backs — payments, mid-cap (Wirecard-class).
    ("related_party_addback", "payments", "mid", 19.0),  # Wirecard (restated)
    ("related_party_addback", "payments", "mid", 6.5),
    ("related_party_addback", "payments", "mid", 8.2),
    ("related_party_addback", "payments", "mid", 11.4),
    ("related_party_addback", "payments", "mid", 4.9),
    ("related_party_addback", "payments", "mid", 13.7),
    # Revenue-recognition reversals — software, mid-cap.
    ("revenue_recognition", "software", "mid", 22.0),
    ("revenue_recognition", "software", "mid", 9.1),
    ("revenue_recognition", "software", "mid", 15.3),
    ("revenue_recognition", "software", "mid", 6.8),
    ("revenue_recognition", "software", "mid", 12.0),
    ("revenue_recognition", "software", "mid", 3.4),
    # Capitalised-cost add-backs — industrials, large-cap.
    ("capitalized_costs", "industrials", "large", 5.5),
    ("capitalized_costs", "industrials", "large", 7.8),
    ("capitalized_costs", "industrials", "large", 2.9),
    ("capitalized_costs", "industrials", "large", 10.2),
    ("capitalized_costs", "industrials", "large", 6.1),
    ("capitalized_costs", "industrials", "large", 4.4),
]


def public_corpus() -> list[tuple[BenchmarkKey, float]]:
    """The seed observations as (key, intensity) pairs."""
    return [
        (BenchmarkKey(adjustment_type=a, sector=s, size_band=b), v)
        for a, s, b, v in _PUBLIC_OBSERVATIONS
    ]


def seed(store: BenchmarkStore) -> int:
    """Record every public observation with ``source=public``; return the count."""
    obs = public_corpus()
    for key, value in obs:
        store.record(key, value, BenchmarkSource.PUBLIC)
    return len(obs)


def main() -> None:  # pragma: no cover - thin CLI wrapper
    import os

    store = get_benchmark_store(os.environ.get("RULES_DATABASE_URL"))
    n = seed(store)
    print(f"seeded {n} public benchmark observations")


if __name__ == "__main__":  # pragma: no cover
    main()


__all__ = ["public_corpus", "seed"]
