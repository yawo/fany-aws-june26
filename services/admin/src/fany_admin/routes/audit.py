"""Audit log + SSE stream routes (AGENTS_14 §2.3 + §6)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse

from fany_admin.auth import AdminPrincipal, require_admin
from fany_admin.models import AuditLogListResponse
from fany_admin.services import AuditService


def audit_log_event_stream(
    service: AuditService,
    *,
    poll_interval_seconds: float = 2.0,
    limit_per_poll: int = 50,
) -> AsyncIterator[str]:
    """SSE frame generator for ``GET /admin/audit-logs/stream`` (AGENTS_14 §6).

    Yields ``event: audit_log\\ndata: <json>\\n\\n`` frames for each admin
    audit log, polling the store for newly-appended rows. A live Redis pub/sub
    is the documented production upgrade; the SSE contract (frame shape +
    ``event: audit_log`` event name) is stable either way.

    Exposed at module scope so the SSE contract is unit-testable without a
    live HTTP server (the infinite stream is driven directly + cancelled after
    the first frame).
    """

    async def _gen() -> AsyncIterator[str]:
        seen: set[str] = set()
        try:
            while True:
                logs, _ = service.list(page=1, limit=limit_per_poll)
                for log in logs:
                    if log.id in seen:
                        continue
                    seen.add(log.id)
                    payload = {
                        "id": log.id,
                        "user_email": log.user_email,
                        "action": log.action,
                        "resource_type": log.resource_type,
                        "created_at": log.created_at,
                    }
                    yield f"event: audit_log\ndata: {json.dumps(payload)}\n\n"
                await asyncio.sleep(poll_interval_seconds)
        except asyncio.CancelledError:  # client disconnect
            return

    return _gen()


def build_router(service: AuditService) -> APIRouter:
    router = APIRouter(prefix="/admin/audit-logs", tags=["admin-audit"])

    @router.get("", response_model=AuditLogListResponse)
    async def list_logs(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
        user_id: Annotated[str | None, Query()] = None,
        action: Annotated[str | None, Query()] = None,
        resource_type: Annotated[str | None, Query()] = None,
        from_ts: Annotated[str | None, Query(alias="from")] = None,
        to_ts: Annotated[str | None, Query(alias="to")] = None,
        page: Annotated[int, Query(ge=1)] = 1,
        limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    ) -> dict[str, Any]:
        logs, total = service.list(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            from_ts=from_ts,
            to_ts=to_ts,
            page=page,
            limit=limit,
        )
        return {"logs": [log.model_dump(mode="json") for log in logs], "total": total}

    @router.get("/stream")
    async def stream(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
    ) -> StreamingResponse:
        """SSE stream of admin audit logs (AGENTS_14 §6)."""
        return StreamingResponse(
            audit_log_event_stream(service),
            media_type="text/event-stream",
        )

    @router.get("/export")
    async def export_logs(
        principal: Annotated[AdminPrincipal, Depends(require_admin)],
        from_ts: Annotated[str | None, Query(alias="from")] = None,
        to_ts: Annotated[str | None, Query(alias="to")] = None,
    ) -> Response:
        logs, _ = service.list(from_ts=from_ts, to_ts=to_ts, page=1, limit=10_000)
        header = "id,user_id,user_email,action,resource_type,resource_id," "ip_address,created_at"
        lines = [header]
        for log in logs:
            lines.append(
                f"{log.id},{log.user_id or ''},{log.user_email or ''},{log.action},"
                f"{log.resource_type},{log.resource_id or ''},{log.ip_address or ''},"
                f"{log.created_at}"
            )
        body = "\n".join(lines) + "\n"
        return Response(
            content=body,
            media_type="application/csv",
            headers={"Content-Disposition": 'attachment; filename="audit-logs.csv"'},
        )

    return router


__all__ = ["audit_log_event_stream", "build_router"]
