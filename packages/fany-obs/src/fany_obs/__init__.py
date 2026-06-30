"""fany-obs: structured logging, health endpoints, LLM cost tracking.

Public surface:
    build_health_app      — FastAPI app with /healthz, /readyz, and /metrics.
    structured_logger     — JSON line logger.
    LLMCostTracker        — persists per-call LLM spend; Prometheus export.
    get_tracer            — OpenTelemetry tracer (no-op if endpoint unset).
    init_tracing          — Configure OTLP export for distributed tracing.
    PrometheusMiddleware  — FastAPI middleware for HTTP metrics.
    record_llm_cost       — Increment Prometheus LLM counters.
    record_pipeline_completion — Record pipeline latency for SLA monitoring.
    API_VERSION           — Current API version prefix (Q6).
"""

from __future__ import annotations

from fany_obs.health import build_health_app, mount_llm_metrics
from fany_obs.llm_tracker import LLMCostTracker
from fany_obs.logging import structured_logger
from fany_obs.metrics import (
    PrometheusMiddleware,
    record_llm_cost,
    record_pipeline_completion,
)
from fany_obs.tracing import get_tracer, init_tracing

# Q6: API versioning — single source of truth for the version prefix
API_VERSION: str = "v1"

__all__ = [
    "API_VERSION",
    "LLMCostTracker",
    "PrometheusMiddleware",
    "build_health_app",
    "get_tracer",
    "init_tracing",
    "mount_llm_metrics",
    "record_llm_cost",
    "record_pipeline_completion",
    "structured_logger",
]
