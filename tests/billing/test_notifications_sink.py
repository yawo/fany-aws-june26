"""Billing NotificationSink wiring (AGENTS_16 §2.10 → PLAN_ADDITION_1 §15).

Confirms the billing service's default sink is the hermetic Null sink, and
that the Http sink POSTs into the standalone notifications service
``/notifications/emit`` endpoint (the documented production seam). The sink
is best-effort: a failed publish never crashes the billing action.
"""

from __future__ import annotations

import threading
import time

import httpx
import uvicorn
from fany_billing.api.app import create_app
from fany_billing.services.notifications import (
    HttpNotificationSink,
    NullNotificationSink,
    emit_notification,
)
from fany_config import new_id
from fany_notifications.api.app import create_app as create_notifications_app
from fany_notifications.storage import InMemoryNotificationStore
from fastapi.testclient import TestClient


def test_default_sink_is_null_when_no_notifications_url() -> None:
    app = create_app()
    assert isinstance(app.state.sink, NullNotificationSink)


def test_http_sink_configured_when_notifications_url_set() -> None:
    app = create_app(
        settings=__import__(
            "fany_billing",
            fromlist=["BillingSettings"],
        ).BillingSettings(notifications_base_url="http://notifications:8098")
    )
    assert isinstance(app.state.sink, HttpNotificationSink)
    assert app.state.sink._base_url == "http://notifications:8098"


def test_http_sink_fans_into_notifications_inbox() -> None:
    """The Http sink POSTs billing events into the notifications service."""
    notif_store = InMemoryNotificationStore()
    notif_app = create_notifications_app(store=notif_store)
    config = uvicorn.Config(notif_app, host="127.0.0.1", port=18099, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.0)
    try:
        sink = HttpNotificationSink("http://127.0.0.1:18099")
        user_id = new_id()
        emit_notification(
            sink,
            user_id=user_id,
            type="credit.low",
            title="Credits running low",
            body="<20%",
        )
        client = TestClient(notif_app)
        resp = client.get(
            "/notifications",
            headers={"X-User-Id": user_id, "X-User-Role": "analyst"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert body["notifications"][0]["type"] == "credit.low"
    finally:
        server.should_exit = True
        thread.join(timeout=2.0)


def test_emit_notification_never_raises_on_sink_failure() -> None:
    """A broken sink must not crash the billing action (best-effort fan-out)."""

    class _BoomSink:
        def emit(self, **kwargs: object) -> None:
            raise RuntimeError("sink down")

    # No exception should propagate.
    emit_notification(
        _BoomSink(),  # type: ignore[arg-type]
        user_id=new_id(),
        type="credit.low",
        title="t",
        body="b",
    )


def test_http_sink_skips_when_user_id_missing() -> None:
    """The Http sink never POSTs when there is no recipient user id."""

    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(201, json={"success": True, "persisted": True})

    sink = HttpNotificationSink("http://notifications", admin_user_id="fany-billing-internal")
    sink._client = httpx.Client(
        base_url="http://notifications", transport=httpx.MockTransport(_handler)
    )
    emit_notification(sink, user_id=None, type="credit.low", title="t", body="b")
    assert seen == []
