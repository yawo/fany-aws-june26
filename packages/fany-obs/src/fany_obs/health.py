from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fany_obs.llm_tracker import LLMCostTracker

from fastapi import FastAPI
from fastapi.responses import JSONResponse

ReadyFn = Callable[[], bool]


def build_health_app(
    service_name: str,
    ready_fn: ReadyFn | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    """Return a FastAPI app with /healthz, /readyz, and /metrics for ``service_name``.

    ``lifespan`` is an optional async context manager that FastAPI runs on
    startup/shutdown; services use it to start background pollers (e.g. the
    AGENTS_04 feedback consumer, the AGENTS_08 audit-bus consumer) that must
    run for the lifetime of the app, not just per-request.
    """
    import os

    from prometheus_client import generate_latest

    # D7: enable Swagger UI /docs in non-production environments
    enable_docs = os.environ.get("FANY_ENV", "production") != "production"
    app = FastAPI(
        title=f"fany-{service_name}",
        docs_url="/docs" if enable_docs else None,
        redoc_url="/redoc" if enable_docs else None,
        lifespan=lifespan,
    )

    @app.get("/metrics")
    async def prometheus_metrics() -> Any:
        from fastapi import Response

        return Response(content=generate_latest(), media_type="text/plain; version=0.0.4")

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @app.get("/readyz")
    async def readyz() -> Any:
        if ready_fn is None:
            return {"status": "ready", "service": service_name}
        try:
            ok = bool(ready_fn())
        except Exception as exc:
            return JSONResponse(
                status_code=503,
                content={"status": "not ready", "service": service_name, "error": str(exc)},
            )
        if ok:
            return {"status": "ready", "service": service_name}
        return JSONResponse(
            status_code=503,
            content={"status": "not ready", "service": service_name},
        )

    return app


def mount_llm_metrics(app: FastAPI, tracker: LLMCostTracker) -> None:
    """Mount GET /metrics/llm on ``app`` exposing the tracker's Prometheus output."""
    from fastapi import Response

    @app.get("/metrics/llm")
    async def llm_metrics() -> Response:
        return Response(content=tracker.metrics(), media_type="text/plain; version=0.0.4")
