from __future__ import annotations

from fany_obs import LLMCostTracker, build_health_app, mount_llm_metrics
from fastapi.testclient import TestClient


def test_metrics_llm_endpoint_exposes_tracker_output() -> None:
    tracker = LLMCostTracker()
    tracker.record("fast_extract", input_tokens=100, output_tokens=50)
    app = build_health_app("svc")
    mount_llm_metrics(app, tracker)
    client = TestClient(app)
    r = client.get("/metrics/llm")
    assert r.status_code == 200
    assert "fany_llm_spend_dollars_total" in r.text
    assert 'category="fast_extract"' in r.text


def test_healthz_still_works_after_mounting_metrics() -> None:
    tracker = LLMCostTracker()
    app = build_health_app("svc")
    mount_llm_metrics(app, tracker)
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
