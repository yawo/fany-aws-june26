"""SSE audit-log stream contract (AGENTS_14 §6 + §8).

The streaming endpoint emits ``event: audit_log`` SSE frames for each admin
audit log. The generator is unit-tested directly (one frame, then cancel) so
the test never blocks on the infinite stream; the RBAC gate is tested via the
HTTP layer with httpx + ASGITransport.
"""

from __future__ import annotations

import asyncio
import json

import httpx
from fany_admin import InMemoryAdminStore, NullAuditEventSink, create_app
from fany_admin.routes.audit import audit_log_event_stream
from fany_admin.services import AuditService

ADMIN_USER = "01HK153X000000000000000008"


async def _first_frame(service: AuditService) -> str:
    gen = audit_log_event_stream(service, poll_interval_seconds=0.01)
    out: list[str] = []
    async for frame in gen:
        out.append(frame)
        if len(out) >= 1:
            break
    return "".join(out)


def test_audit_log_sse_stream_yields_audit_log_frame() -> None:
    store = InMemoryAdminStore()
    store.append_audit_log(
        user_id=ADMIN_USER,
        user_email="admin@fany.example",
        action="user.invited",
        resource_type="user",
        resource_id="01HK153X000000000000000099",
        details={"email": "seed@example.com"},
        ip_address="127.0.0.1",
    )
    service = AuditService(store)
    body = asyncio.run(asyncio.wait_for(_first_frame(service), timeout=5.0))
    assert "event: audit_log" in body
    assert "data: " in body
    line = next(ln for ln in body.splitlines() if ln.startswith("data: "))
    payload = json.loads(line[len("data: ") :])
    assert {"id", "user_email", "action", "resource_type", "created_at"} <= payload.keys()


def test_audit_log_sse_stream_requires_admin() -> None:
    """AGENTS_14 §3: non-admin callers get 403 on the stream endpoint too."""
    app = create_app(store=InMemoryAdminStore(), sink=NullAuditEventSink())

    async def _check() -> int:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(
                "/admin/audit-logs/stream",
                headers={"X-User-Id": ADMIN_USER, "X-User-Role": "analyst"},
            )
            return resp.status_code

    assert asyncio.run(asyncio.wait_for(_check(), timeout=5.0)) == 403
