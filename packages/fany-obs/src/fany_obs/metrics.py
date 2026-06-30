"""Prometheus metrics for Fany services.

Provides standard HTTP + LLM + pipeline metrics and a FastAPI middleware.
"""

from __future__ import annotations

import time
from typing import Any

from prometheus_client import Counter, Histogram, make_asgi_app
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

# -- Standard metrics ----------------------------------------------------------

http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

llm_calls_total = Counter(
    "llm_calls_total",
    "Total LLM API calls",
    ["model"],
)

llm_cost_total = Counter(
    "llm_cost_total",
    "Total LLM cost in USD",
    ["model"],
)

# -- SLA / pipeline metrics (O6) ----------------------------------------------

# ponytail: no deal_id label — would explode cardinality. Use logs for per-deal.
pipeline_latency_seconds = Histogram(
    "pipeline_latency_seconds",
    "End-to-end pipeline latency in seconds",
    buckets=[
        60,
        300,
        900,
        1800,
        3600,
        7200,
        14400,
        28800,
        43200,
        86400,
        172800,
        259200,
    ],
)


# -- Helper functions ----------------------------------------------------------


def metrics_app() -> Any:
    """Return an ASGI app that serves /metrics."""
    return make_asgi_app()


def record_llm_cost(model: str, tokens: int, cost_usd: float) -> None:
    """Increment Prometheus LLM counters for a single call."""
    llm_calls_total.labels(model=model).inc()
    llm_cost_total.labels(model=model).inc(cost_usd)


def record_pipeline_completion(deal_id: str, start_time: float, end_time: float) -> None:
    """Record pipeline latency for a completed deal."""
    duration = end_time - start_time
    pipeline_latency_seconds.observe(duration)


# -- FastAPI middleware --------------------------------------------------------


class PrometheusMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware that records HTTP request metrics."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        method = request.method
        path = request.url.path
        start = time.perf_counter()
        response: Response = await call_next(request)
        duration = time.perf_counter() - start
        http_requests_total.labels(method=method, path=path, status=response.status_code).inc()
        http_request_duration_seconds.labels(method=method, path=path).observe(duration)
        return response
