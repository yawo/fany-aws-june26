"""Redis stream publisher for domain events.

AGENTS_01 emits ``document.ingested`` so AGENTS_03 can pick up new documents
without polling. The stream name ``fany.events`` is the contract published in
AGENTS_01.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import redis

if TYPE_CHECKING:
    from fany_config.audit_event import AuditEvent

log = logging.getLogger("fany_ingestion.events")

#: Shared audit stream AGENTS_08 consumes (see fany_config.audit_event).
AUDIT_STREAM = "fany:audit"


class EventPublisher:
    """Publishes domain events to a Redis stream."""

    def __init__(self, redis_url: str, stream: str = "fany.events") -> None:
        self._stream = stream
        self._redis = redis.Redis.from_url(redis_url, decode_responses=True)

    def publish(self, event: str, payload: dict[str, Any]) -> str:
        body: dict[str, str] = {
            "event": event,
            "ts": datetime.now(UTC).isoformat(),
        }
        body.update({k: str(v) for k, v in payload.items()})
        from typing import cast

        xadd = cast("Any", self._redis.xadd)
        result: Any = xadd(self._stream, body)
        return str(result)

    def publish_document_ingested(self, document_ulid: str, deal_id: str, kind: str) -> str:
        return self.publish(
            "document.ingested",
            {"document_ulid": document_ulid, "deal_id": deal_id, "kind": kind},
        )

    def publish_audit(self, event: AuditEvent) -> str | None:
        """Publish a canonical ``AuditEvent`` to ``fany:audit`` (DD M6).

        Best-effort: the metadata/lifecycle change is already committed when
        this runs, so a Redis outage must not fail the request — it logs a
        warning instead. Payload shape matches the other producers:
        ``{"event": <json envelope>}``.
        """
        try:
            from typing import cast

            xadd = cast("Any", self._redis.xadd)
            result: Any = xadd(AUDIT_STREAM, {"event": json.dumps(event.model_dump(mode="json"))})
            return str(result)
        except Exception as exc:  # best-effort by design (see docstring)
            log.warning("audit publish failed for %s: %s", event.event, exc)
            return None


class NullEventPublisher:
    """No-op publisher for tests that have no Redis."""

    def __init__(self, stream: str = "fany.events") -> None:
        self._stream = stream
        self.published: list[dict[str, Any]] = []
        self.audit_events: list[AuditEvent] = []

    def publish(self, event: str, payload: dict[str, Any]) -> str:
        record = {"event": event, "payload": payload}
        self.published.append(record)
        return f"null-{len(self.published)}"

    def publish_document_ingested(self, document_ulid: str, deal_id: str, kind: str) -> str:
        return self.publish(
            "document.ingested",
            {"document_ulid": document_ulid, "deal_id": deal_id, "kind": kind},
        )

    def publish_audit(self, event: AuditEvent) -> str:
        """Capture the audit event for assertions instead of publishing."""
        self.audit_events.append(event)
        return f"null-audit-{len(self.audit_events)}"
