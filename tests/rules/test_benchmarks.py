"""test_benchmarks: benchmark intelligence (AGENTS_25).

Distribution stats per (adjustment_type, sector, size_band), with two hard
rules: n < MIN_CORPUS shows "insufficient corpus" (never fake confidence), and
no company name can enter the store (the record body has no name field).
"""

from __future__ import annotations

from fany_rules.api.app import create_app
from fany_rules.runner import NullAuditBus, NullFeedbackStream, RulesRunner
from fany_rules.store import InMemoryRuleStore
from fastapi.testclient import TestClient


def _client() -> TestClient:
    runner = RulesRunner(
        store=InMemoryRuleStore(),
        audit_bus=NullAuditBus(),
        feedback_stream=NullFeedbackStream(),
    )
    return TestClient(create_app(runner=runner))


def _record(client: TestClient, value: float, source: str = "engagement") -> None:
    r = client.post(
        "/benchmarks/record",
        json={
            "adjustment_type": "lease_capitalisation",
            "sector": "software",
            "size_band": "50-250m",
            "value": value,
            "source": source,
        },
    )
    assert r.status_code == 201


def test_insufficient_corpus_below_min() -> None:
    client = _client()
    for v in (8.0, 10.0):  # n=2 < MIN_CORPUS
        _record(client, v)
    r = client.get(
        "/benchmarks/adjustment/lease_capitalisation",
        params={"sector": "software", "size_band": "50-250m"},
    )
    body = r.json()
    assert body["n"] == 2
    assert body["insufficient"] is True
    assert body["p50"] is None


def test_distribution_with_enough_observations() -> None:
    client = _client()
    for v in (8.0, 10.0, 12.0, 14.0, 19.0):  # n=5 == MIN_CORPUS
        _record(client, v, source="public")
    r = client.get(
        "/benchmarks/adjustment/lease_capitalisation",
        params={"sector": "software", "size_band": "50-250m"},
    )
    body = r.json()
    assert body["n"] == 5
    assert body["insufficient"] is False
    assert body["p25"] is not None and body["p50"] == 12.0 and body["p75"] is not None
    assert body["source_mix"] == {"public": 5}


def test_benchmark_position_chip() -> None:
    client = _client()
    for v in (8.0, 10.0, 12.0, 14.0, 16.0):  # n=5
        _record(client, v, source="public")
    r = client.get(
        "/benchmarks/adjustment/lease_capitalisation/position",
        params={"sector": "software", "size_band": "50-250m", "value": 19.0},
    )
    body = r.json()
    assert body["insufficient"] is False
    assert body["percentile"] == 100.0  # 19.0 above the whole corpus
    assert body["n"] == 5


def test_benchmark_position_insufficient_hides_percentile() -> None:
    client = _client()
    _record(client, 9.0)  # n=1 < MIN_CORPUS
    r = client.get(
        "/benchmarks/adjustment/lease_capitalisation/position",
        params={"sector": "software", "size_band": "50-250m", "value": 19.0},
    )
    assert r.json()["insufficient"] is True
    assert r.json()["percentile"] is None


def test_unseeded_bucket_is_insufficient() -> None:
    client = _client()
    r = client.get(
        "/benchmarks/adjustment/goodwill",
        params={"sector": "biotech", "size_band": "1b+"},
    )
    body = r.json()
    assert body["n"] == 0 and body["insufficient"] is True


def test_record_analysis_writes_one_observation_per_adjustment() -> None:
    client = _client()
    r = client.post(
        "/benchmarks/record-analysis",
        json={
            "adjustments": [
                {"rule_id": "cfi.lease.capitalisation", "delta_amount": -1900.0},
                {"rule_id": "cfi.lease.capitalisation", "delta_amount": -1000.0},
            ],
            "reported_ebitda": 10000.0,
            "sector": "software",
            "size_band": "50-250m",
            "source": "public",
        },
    )
    assert r.status_code == 201
    assert r.json()["count"] == 2
    # Both landed in the same bucket -> distribution now has n=2 there.
    dist = client.get(
        "/benchmarks/adjustment/cfi.lease.capitalisation",
        params={"sector": "software", "size_band": "50-250m"},
    ).json()
    assert dist["n"] == 2


def test_record_analysis_skips_when_ebitda_zero() -> None:
    from fany_config import benchmark_observations

    obs = benchmark_observations(
        [{"rule_id": "r", "delta_amount": -100.0}],
        reported_ebitda=0.0,
        sector="s",
        size_band="b",
    )
    assert obs == []  # no divide-by-zero artefact


def test_record_body_has_no_company_name_field() -> None:
    # Anonymisation is structural: a name in the body is silently ignored by the
    # schema (extra fields rejected/ignored), so it can never be stored.
    from fany_config import BenchmarkKey

    key = BenchmarkKey(adjustment_type="x", sector="s", size_band="b")
    assert "company" not in key.model_dump()
    assert "name" not in key.model_dump()


def test_corpus_summary_counts_observations_and_sources() -> None:
    """AGENTS_25 moat metric: /benchmarks/corpus totals observations + source mix."""
    client = _client()
    _record(client, 0.10, source="engagement")
    _record(client, 0.12, source="engagement")
    _record(client, 0.15, source="public")
    summary = client.get("/benchmarks/corpus").json()
    assert summary["total_observations"] == 3
    assert summary["buckets"] == 1  # one (type, sector, size_band) bucket
    assert summary["by_source"] == {"engagement": 2, "public": 1}
