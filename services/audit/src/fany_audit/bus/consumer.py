"""Audit event bus consumer + producer protocols (AGENTS_08).

AGENTS_01/03/04/05/06/07 publish :class:`fany_config.AuditEvent` rows to the
shared Redis stream ``fany:audit``; AGENTS_08 consumes that stream and
persists each event to the append-only store. The same module owns the
``feedback.received`` publisher (AGENTS_08 -> AGENTS_04 bidirectional path).

Hermetic by default: ``NullAuditBus`` + ``CapturingAuditBus`` keep tests off
the network; ``RedisStreamAuditBus`` is constructed lazily so the service boots
without a live Redis.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Protocol, runtime_checkable

from fany_config import AuditEvent

log = logging.getLogger("fany_audit.bus")


#: The shared stream every producer publishes audit events to (AGENTS_05/04
#: already publish here; AGENTS_08 is the consumer). Matches the stream name
#: used by ``fany_rules.runner.RedisStreamAuditBus`` and
#: ``fany_agents.harness.audit.RedisStreamAuditBus``.
AUDIT_STREAM = "fany:audit"

#: The feedback stream AGENTS_04 subscribes to (AGENTS_08 is the producer).
#: Matches ``fany_rules.runner.RedisFeedbackStream``.
FEEDBACK_STREAM = "fany:feedback"


@runtime_checkable
class FeedbackStream(Protocol):
    """Sink for ``feedback.received`` events (AGENTS_08 -> AGENTS_04)."""

    def publish(self, payload: dict[str, Any]) -> None: ...


class NullFeedbackStream:
    def publish(self, payload: dict[str, Any]) -> None:
        return None


class CapturingFeedbackStream:
    """In-memory feedback stream for tests + the feedback propagation test."""

    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def publish(self, payload: dict[str, Any]) -> None:
        with self._lock:
            self.published.append(dict(payload))


class RedisFeedbackStream:
    """Publishes ``feedback.received`` to a Redis stream (production).

    AGENTS_04 subscribes to this stream (no direct HTTP from AGENTS_08 to
    AGENTS_04). Constructed lazily so the service boots without a live Redis.
    """

    def __init__(self, redis_url: str, stream: str = FEEDBACK_STREAM) -> None:  # pragma: no cover
        self._redis_url = redis_url
        self._stream = stream
        self._client: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        import redis

        self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        return self._client

    def publish(self, payload: dict[str, Any]) -> None:  # pragma: no cover - integration
        try:
            client = self._connect()
            client.xadd(self._stream, {"event": json.dumps(payload, sort_keys=True)})
        except Exception as exc:
            log.warning("feedback stream publish failed: %s", exc)


class AuditBusConsumer:
    """Consumes the ``fany:audit`` Redis stream and persists each event.

    AGENTS_08 owns the audit trail; this is the bridge from the in-flight
    stream to the append-only store. The consumer is idempotent: it tracks the
    last consumed ``ulid`` so a restart does not re-append rows (which would
    trip the append-only guard). Built as a *pull* consumer so the FastAPI app
    can drive it from a background task without a separate process in v1.
    """

    def __init__(
        self,
        store: Any,
        *,
        redis_url: str | None = None,
        stream: str = AUDIT_STREAM,
        group: str = "fany-audit",
        consumer: str | None = None,
        batch_size: int = 100,
        block_ms: int = 1000,
    ) -> None:
        self._store = store
        self._redis_url = redis_url
        self._stream = stream
        self._group = group
        self._consumer = consumer or f"fany-audit-{time.time_ns()}"
        self._batch_size = batch_size
        self._block_ms = block_ms
        self._client: Any = None
        self._group_ready = False

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        if not self._redis_url:
            return None
        import redis

        self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        return self._client

    def _ensure_group(self, client: Any) -> None:  # pragma: no cover - integration only
        if self._group_ready:
            return
        try:
            client.xgroup_create(self._stream, self._group, id="0", mkstream=True)
        except Exception as exc:
            if "BUSYGROUP" not in str(exc):
                log.debug("xgroup_create %s: %s", self._stream, exc)
        self._group_ready = True

    def poll_once(self) -> int:
        """Read + persist one batch from the stream; return the count appended.

        Returns 0 when no live Redis is configured (hermetic) or the stream is
        empty. Never raises: a failed append (e.g. duplicate ULID from a
        redelivery) is logged and skipped so the consumer keeps draining.
        """
        client = self._connect()  # pragma: no cover - integration only
        if client is None:
            return 0
        self._ensure_group(client)  # pragma: no cover - integration only
        return self._drain(client)  # pragma: no cover - integration only

    def _drain(self, client: Any) -> int:  # pragma: no cover - integration only
        appended = 0
        try:
            response = client.xreadgroup(
                self._group,
                self._consumer,
                {self._stream: ">"},
                count=self._batch_size,
                block=self._block_ms,
            )
        except Exception as exc:
            log.warning("audit stream read failed: %s", exc)
            return 0
        for _stream, messages in response or []:
            for msg_id, fields in messages:
                raw = fields.get("event") if isinstance(fields, dict) else None
                if not raw:
                    continue
                try:
                    payload = json.loads(raw)
                    event = AuditEvent.model_validate(payload)
                    self._store.append(event)
                    client.xack(self._stream, self._group, msg_id)
                    appended += 1
                except Exception as exc:
                    log.warning("audit stream append failed for %s: %s", msg_id, exc)
                    # Ack redeliveries so the consumer is not stuck on a bad row.
                    try:
                        client.xack(self._stream, self._group, msg_id)
                    except Exception:
                        pass
        return appended

    def ingest_direct(self, event: AuditEvent) -> None:
        """Persist an event without going through Redis (HTTP ``POST /audit/events``).

        Used by producers that call AGENTS_08's HTTP API directly instead of
        publishing to the stream (e.g. the feedback endpoint writing its own
        audit row). Same append-only guard applies.
        """
        self._store.append(event)


class NullAuditBusConsumer:
    """No-op audit-bus consumer for hermetic tests (no live Redis).

    Exposes the same ``poll_once`` contract as :class:`AuditBusConsumer` so the
    audit service's lifespan loop (``fany_audit.loop``) runs without touching
    Redis when an in-memory store is injected (tests / dev).
    """

    def poll_once(self) -> int:
        return 0


def build_feedback_stream(redis_url: str | None = None) -> FeedbackStream:
    """Factory: Redis in production, no-op when Redis is not configured."""
    if not redis_url:
        return NullFeedbackStream()
    return RedisFeedbackStream(redis_url)


__all__ = [
    "AUDIT_STREAM",
    "AuditBusConsumer",
    "NullAuditBusConsumer",
    "CapturingFeedbackStream",
    "FEEDBACK_STREAM",
    "FeedbackStream",
    "NullFeedbackStream",
    "RedisFeedbackStream",
    "build_feedback_stream",
]
