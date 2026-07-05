"""Public benchmark corpus seed (AGENTS_25): buckets clear MIN_CORPUS, no names."""

from __future__ import annotations

from fany_config import BenchmarkKey
from fany_config.benchmark import MIN_CORPUS
from fany_rules.benchmarks import InMemoryBenchmarkStore
from fany_rules.seed_corpus import public_corpus, seed


def test_seed_clears_min_corpus_with_real_percentiles() -> None:
    store = InMemoryBenchmarkStore()
    n = seed(store)
    assert n >= MIN_CORPUS
    # The payments related-party bucket should have a usable distribution.
    key = BenchmarkKey(adjustment_type="related_party_addback", sector="payments", size_band="mid")
    dist = store.get(key)
    assert dist.n >= MIN_CORPUS
    assert not dist.insufficient
    assert dist.p25 is not None and dist.p50 is not None and dist.p75 is not None
    assert dist.p25 <= dist.p50 <= dist.p75
    assert dist.source_mix == {"public": dist.n}


def test_seed_records_no_company_identity() -> None:
    """Structural anonymisation: keys carry only the three bucketing dims."""
    for key, _value in public_corpus():
        blob = " ".join(key.as_tuple()).lower()
        assert "wirecard" not in blob
        assert set(key.model_dump().keys()) == {"adjustment_type", "sector", "size_band"}
