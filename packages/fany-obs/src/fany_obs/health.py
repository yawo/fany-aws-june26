"""Health/readiness FastAPI app factory.

`build_health_app(service_name, ready_fn)` returns an app exposing:
    GET /healthz  -> 200 {"status": "ok", "service": <name>}   (liveness)
    GET /readyz   -> 200 if ready_fn() else 503                 (readiness)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fany_obs.llm_tracker import LLMCostTracker

from fastapi import FastAPI
from fastapi.responses import JSONResponse

ReadyFn = Callable[[], bool]


def build_health_app(service_name: str, ready_fn: ReadyFn | None = None) -> FastAPI:
    """Return a FastAPI app with /healthz and /readyz for ``service_name``."""
    app = FastAPI(title=f"{service_name} health", docs_url=None, redoc_url=None)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @app.get("/readyz")
    async def readyz() -> Any:
        if ready_fn is None:
            return {"status": "ready", "service": service_name}
        try:
            ok = bool(ready_fn())
        except Exception as exc:  # noqa: BLE001 - readiness should never 500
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


def mount_llm_metrics(app: FastAPI, tracker: LLMCostTracker) -> None:  # noqa: F821
    """Mount GET /metrics/llm on ``app`` exposing the tracker's Prometheus output."""
    from fastapi import Response

    @app.get("/metrics/llm")
    async def llm_metrics() -> Response:
        return Response(content=tracker.metrics(), media_type="text/plain; version=0.0.4")
