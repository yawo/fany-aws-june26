"""fany-obs: structured logging, health endpoints, LLM cost tracking.

Public surface:
    build_health_app      — FastAPI app with /healthz and /readyz.
    structured_logger     — JSON line logger.
    LLMCostTracker        — persists per-call LLM spend; Prometheus export.
    get_tracer            — OpenTelemetry tracer (no-op if endpoint unset).
"""

from __future__ import annotations

from fany_obs.health import build_health_app, mount_llm_metrics
from fany_obs.llm_tracker import LLMCostTracker
from fany_obs.logging import structured_logger
from fany_obs.tracing import get_tracer

__all__ = [
    "LLMCostTracker",
    "build_health_app",
    "mount_llm_metrics",
    "get_tracer",
    "structured_logger",
]
