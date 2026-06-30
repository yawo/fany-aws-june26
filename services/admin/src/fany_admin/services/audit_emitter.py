"""Audit-trail emission for admin actions (AGENTS_14 §4).

Every admin action emits *two* audit records:
  1. A row in the local ``audit_logs`` table (the admin-facing trail; queried
     by ``GET /admin/audit-logs``).
  2. An :class:`fany_config.AuditEvent` published to the AGENTS_08 audit trail
     (the canonical, versioned, append-only trail; EU AI Act record-keeping).

This keeps the two trails consistent: the admin panel reads its own
``audit_logs`` for a fast, filterable view, while the canonical trail is the
one a downstream auditor signs + exports (AGENTS_08 ``POST /audit/export``).

The AGENTS_08 emission is best-effort: a failed publish (no live Redis, audit
service down) is logged but never crashes the admin action (mirrors the
``NullAuditBus`` posture used across fany). The local ``audit_logs`` row is
the source of truth for the admin panel.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Protocol

from fany_config import AuditEvent, AuditEventType

from fany_admin.auth import AdminPrincipal
from fany_admin.storage import AdminStore

log = logging.getLogger("fany_admin.audit")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class AuditEventSink(Protocol):
    """Sink for AGENTS_08 ``AuditEvent`` publishes (admin -> AGENTS_08)."""

    def publish(self, event: AuditEvent) -> None: ...


class NullAuditEventSink:
    """No-op sink for hermetic tests (no live Redis / audit service)."""

    def publish(self, event: AuditEvent) -> None:
        return None


class HttpAuditEventSink:
    """Publishes admin AuditEvents to AGENTS_08 over HTTP (production).

    Calls ``POST /audit/events`` on the audit service. Constructed lazily so
    the admin service boots without a live audit service (the local
    ``audit_logs`` row is still written; the canonical trail catches up via the
    Redis stream consumer in production).
    """

    def __init__(self, base_url: str, *, timeout: float = 5.0) -> None:  # pragma: no cover
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        import httpx

        self._client = httpx.Client(base_url=self._base_url, timeout=self._timeout)
        return self._client

    def publish(self, event: AuditEvent) -> None:  # pragma: no cover - integration
        try:
            client = self._connect()
            resp = client.post("/audit/events", json={"event": event.model_dump(mode="json")})
            if resp.status_code == 409:
                # Already appended (idempotent redelivery) — benign.
                return
            resp.raise_for_status()
        except Exception as exc:
            log.warning("audit event publish to AGENTS_08 failed: %s", exc)


# Map an admin action string -> the AGENTS_08 AuditEventType member. The action
# vocabulary is the AGENTS_14 §4 list; new admin actions add a mapping here.
_ACTION_TO_EVENT_TYPE: dict[str, AuditEventType] = {
    "user.invited": AuditEventType.USER_INVITED,
    "user.deactivated": AuditEventType.USER_DEACTIVATED,
    "user.role_changed": AuditEventType.USER_ROLE_CHANGED,
    "user.password_reset": AuditEventType.USER_PASSWORD_RESET,
    "organization.created": AuditEventType.ORGANIZATION_CREATED,
    "organization.credits_adjusted": AuditEventType.ORGANIZATION_CREDITS_ADJUSTED,
    "organization.tier_changed": AuditEventType.ORGANIZATION_TIER_CHANGED,
    "feature.enabled": AuditEventType.FEATURE_ENABLED,
    "feature.disabled": AuditEventType.FEATURE_DISABLED,
    "feature.override_set": AuditEventType.FEATURE_OVERRIDE_SET,
    "system.maintenance_enabled": AuditEventType.SYSTEM_MAINTENANCE_ENABLED,
    "system.maintenance_disabled": AuditEventType.SYSTEM_MAINTENANCE_DISABLED,
}


def emit_audit(
    store: AdminStore,
    sink: AuditEventSink,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None,
    details: dict[str, Any],
    principal: AdminPrincipal,
    actor_email: str | None = None,
) -> None:
    """Append a local ``audit_logs`` row + publish an AGENTS_08 AuditEvent.

    Best-effort on the AGENTS_08 publish: a failure is logged, never raised.
    The local row is the source of truth for ``GET /admin/audit-logs``.
    """
    store.append_audit_log(
        user_id=principal.user_id,
        user_email=actor_email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
        ip_address=principal.ip_address,
    )
    event_type = _ACTION_TO_EVENT_TYPE.get(action)
    if event_type is None:
        # Unknown admin action: still log locally, skip the canonical trail
        # (the closed AuditEventType vocabulary is the integrity contract).
        log.debug("no AuditEventType mapping for admin action %r", action)
        return
    try:
        event = AuditEvent(
            ts=_now_iso(),
            event=event_type,
            actor=principal.user_id,
            extra={
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "details": details,
                "ip_address": principal.ip_address,
                "user_email": actor_email,
            },
        )
        sink.publish(event)
    except Exception as exc:
        log.warning("audit event construction/publish failed: %s", exc)


__all__ = [
    "AuditEventSink",
    "HttpAuditEventSink",
    "NullAuditEventSink",
    "emit_audit",
]
