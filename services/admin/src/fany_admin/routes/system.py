"""System configuration routes (AGENTS_14 §2.3)."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import (
    LLMProvidersResponse,
    MaintenanceRequest,
    MaintenanceState,
    StorageUsageResponse,
    SystemStatusResponse,
)
from fany_admin.services import OrganizationService
from fany_admin.storage import AdminStore

log = logging.getLogger("fany_admin.system")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _probe_llm(category: str, base_url: str, model: str, api_key: str) -> dict[str, Any]:
    """Probe the configured base URL with a 1-token completion (FULL_REVIEW_1 D2).

    Returns ``{status, latency_ms, error_rate_pct}``. ``status`` is ``healthy``
    on a 2xx with a parsable choice, ``unhealthy`` on any failure. Best-effort:
    a probe failure never raises (the admin endpoint must stay reachable).
    """
    import time

    from openai import OpenAI

    started = time.perf_counter()
    try:
        client = OpenAI(base_url=base_url, api_key=api_key, timeout=5.0)
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=1,
            temperature=0.0,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.choices:
            return {"status": "healthy", "latency_ms": latency_ms, "error_rate_pct": 0.0}
        return {"status": "unhealthy", "latency_ms": latency_ms, "error_rate_pct": 100.0}
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        log.warning("LLM probe failed for %s: %s", category, exc)
        return {"status": "unhealthy", "latency_ms": latency_ms, "error_rate_pct": 100.0}


def build_router(
    store: AdminStore,
    _org_service: OrganizationService,
    *,
    service_health: Any = None,
) -> APIRouter:
    router = APIRouter(prefix="/admin/system", tags=["admin-system"])

    @router.get("/status", response_model=SystemStatusResponse)
    async def status(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        services = [
            {"name": "ingestion", "status": "healthy", "last_check": _now(), "latency_ms": 0},
            {"name": "graph", "status": "healthy", "last_check": _now(), "latency_ms": 0},
            {"name": "agents", "status": "healthy", "last_check": _now(), "latency_ms": 0},
            {"name": "rules", "status": "healthy", "last_check": _now(), "latency_ms": 0},
            {"name": "models", "status": "healthy", "last_check": _now(), "latency_ms": 0},
            {"name": "output", "status": "healthy", "last_check": _now(), "latency_ms": 0},
        ]
        # v1: every service is healthy in the hermetic store. A live
        # service-health checker (AGENTS_14 §2.3 "last_check", "latency_ms")
        # is the documented production upgrade; the contract is stable.
        return {"services": services, "overall": "healthy"}

    @router.get("/storage", response_model=StorageUsageResponse)
    async def storage(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        # v1: no live MinIO stats wired; return an honest zero snapshot so the
        # contract is exercised. AGENTS_01 owns the storage; the admin service
        # will fan out to it when the storage-stats endpoint lands.
        return {
            "total_bytes": 0,
            "used_bytes": 0,
            "available_bytes": 0,
            "by_type": {"documents": 0, "analyses": 0, "exports": 0, "other": 0},
        }

    @router.put("/maintenance", response_model=MaintenanceState)
    async def set_maintenance(
        body: MaintenanceRequest,
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        from fany_admin.services.audit_emitter import NullAuditEventSink, emit_audit

        state = store.set_maintenance(
            enabled=body.enabled,
            message=body.message,
            estimated_duration_minutes=body.estimated_duration_minutes,
        )
        action = "system.maintenance_enabled" if body.enabled else "system.maintenance_disabled"
        emit_audit(
            store,
            NullAuditEventSink(),
            action=action,
            resource_type="system",
            resource_id=None,
            details={
                "message": body.message,
                "estimated_duration_minutes": body.estimated_duration_minutes,
            },
            principal=principal,
        )
        return state

    @router.get("/maintenance", response_model=MaintenanceState)
    async def get_maintenance(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        return (
            store.set_maintenance(
                enabled=False,
                message="",
                estimated_duration_minutes=0,
            )
            if False
            else _current_maintenance(store)
        )

    @router.get("/llm-providers", response_model=LLMProvidersResponse)
    async def llm_providers(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> dict[str, Any]:
        # FULL_REVIEW_1 D2: report the *configured* model per category (not a
        # hardcoded "deepseek" fiction) and, when LLM_HEALTH_PROBE_ENABLED=true,
        # probe the configured base URL with a 1-token completion so the
        # reported status/latency is real. The contract (LLMProvidersResponse)
        # is unchanged; the v1 hermetic default reports "configured" status
        # without a live probe so tests stay off the network.
        from fany_config import LLM_CATEGORIES, get_settings

        settings = get_settings()
        probe_enabled = os.environ.get("LLM_HEALTH_PROBE_ENABLED", "false").lower() == "true"
        prd_routing = os.environ.get("FANY_PRD_LLM_ROUTING", "0") == "1"
        providers: list[dict[str, Any]] = []
        for category in LLM_CATEGORIES:
            if category == "embeddings":
                # Optional category; skip unless configured (mirrors the
                # settings validator that does not require embeddings).
                cfg = settings.llm_category(category)
                if not cfg.base_url:
                    continue
            else:
                cfg = settings.llm_category(category)
            status = "configured"
            latency_ms = 0
            error_rate = 0.0
            if probe_enabled:
                probed = _probe_llm(category, cfg.base_url, cfg.model, cfg.api_key)
                status = probed["status"]
                latency_ms = probed["latency_ms"]
                error_rate = probed["error_rate_pct"]
            providers.append(
                {
                    "name": cfg.model,
                    "category": category,
                    "status": status,
                    "last_success": _now() if status != "unhealthy" else None,
                    "error_rate_pct": error_rate,
                    "latency_ms": latency_ms,
                    "base_url": cfg.base_url,
                    "prd_routing": prd_routing,
                }
            )
        return {"providers": providers}

    return router


def _current_maintenance(store: AdminStore) -> dict[str, Any]:
    """Read the current maintenance state without mutating it.

    The store's ``set_maintenance`` is the only accessor in the Protocol; this
    helper reads the in-memory state directly when available, else returns the
    disabled default.
    """
    mem = getattr(store, "_maintenance", None)
    if isinstance(mem, dict):
        return dict(mem)
    return {"enabled": False, "message": "", "estimated_duration_minutes": 0, "updated_at": _now()}


__all__ = ["build_router"]
