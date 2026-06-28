"""Redis stream publisher for domain events.

AGENTS_01 emits ``document.ingested`` so AGENTS_03 can pick up new documents
without polling. The stream name ``fany.events`` is the contract published in
AGENTS_01.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import redis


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


class NullEventPublisher:
    """No-op publisher for tests that have no Redis."""

    def __init__(self, stream: str = "fany.events") -> None:
        self._stream = stream
        self.published: list[dict[str, Any]] = []

    def publish(self, event: str, payload: dict[str, Any]) -> str:
        record = {"event": event, "payload": payload}
        self.published.append(record)
        return f"null-{len(self.published)}"

    def publish_document_ingested(self, document_ulid: str, deal_id: str, kind: str) -> str:
        return self.publish(
            "document.ingested",
            {"document_ulid": document_ulid, "deal_id": deal_id, "kind": kind},
        )
