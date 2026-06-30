"""OpenTelemetry tracer setup.

No-op tracer provider when OTEL endpoint is unset, so services stay cheap
to run in dev without an OTEL collector.
"""

from __future__ import annotations

import os
from typing import Any

from fany_config import get_settings

_tracer: Any = None


def init_tracing(service_name: str) -> Any:
    """Configure OTLP export using OTEL_EXPORTER_OTLP_ENDPOINT env var.

    Returns the configured tracer. Falls back to no-op when the env var is unset.
    """
    global _tracer
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        from opentelemetry.trace import NoOpTracer

        _tracer = NoOpTracer()
        return _tracer

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(service_name)
    return _tracer


def get_tracer(service_name: str | None = None) -> Any:
    """Return a tracer; no-op when OTEL endpoint unset."""
    global _tracer
    if _tracer is not None:
        return _tracer
    try:
        settings = get_settings()
    except Exception:
        settings = None

    endpoint = settings.otel_exporter_otlp_endpoint if settings else None
    name = service_name or (settings.otel_service_name if settings else "fany")

    if not endpoint:
        from opentelemetry.trace import NoOpTracer

        _tracer = NoOpTracer()
        return _tracer

    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(name)
    return _tracer
