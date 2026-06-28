"""Audit bus for agent harness state transitions (AGENTS_05).

The harness emits an audit event on every state transition (AGENTS_05 success
criterion: "Every state transition produces an audit event on the bus"). The
envelope is the canonical ``AuditEnvelope`` (owned by AGENTS_08, contract in
``fany_config``); the bus is the same Redis stream the rules service publishes
to so AGENTS_08 subscribes to one stream for the whole platform.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol, runtime_checkable

log = logging.getLogger("fany_agents.harness.audit")


@runtime_checkable
class AuditBus(Protocol):
    def publish(self, event: dict[str, Any]) -> None: ...


class NullAuditBus:
    """No-op bus for hermetic tests (no live Redis)."""

    def publish(self, event: dict[str, Any]) -> None:
        return None


class CapturingAuditBus:
    """In-memory bus that records every event (used by tests + resumability)."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish(self, event: dict[str, Any]) -> None:
        self.events.append(dict(event))

    def for_deal(self, deal_id: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("deal_id") == deal_id]

    def event_types(self) -> list[str]:
        return [str(e.get("event")) for e in self.events]


class RedisStreamAuditBus:
    """Publishes audit events to a Redis stream (production).

    AGENTS_08 subscribes to the same stream; this is the shared event bus
    described in EXEC.md Wave 4. Constructed lazily so the harness boots
    without a live Redis.
    """

    def __init__(self, redis_url: str, stream: str = "fany:audit") -> None:
        self._redis_url = redis_url
        self._stream = stream
        self._client: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._client is not None:
            return self._client
        import redis

        self._client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        return self._client

    def publish(self, event: dict[str, Any]) -> None:  # pragma: no cover - integration
        try:
            client = self._connect()
            client.xadd(self._stream, {"event": json.dumps(event, sort_keys=True)})
        except Exception as exc:  # noqa: BLE001 - audit must never crash a run
            log.warning("audit bus publish failed: %s", exc)


__all__ = [
    "AuditBus",
    "CapturingAuditBus",
    "NullAuditBus",
    "RedisStreamAuditBus",
]
