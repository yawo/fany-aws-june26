"""Rules engine runner + audit bus (AGENTS_04).

Glues the store, evaluator, and audit-bus publisher together. The runner is
what ``POST /rules/run`` calls; it is also the single place that publishes
``feedback.received`` events to the Redis stream so AGENTS_04's own feedback
endpoint and the AGENTS_08 -> AGENTS_04 bidirectional path share one code path.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol, runtime_checkable

from fany_rules.evaluator import Engine, RunResult
from fany_rules.rule import FeedbackRecord, FeedbackRequest
from fany_rules.store import RuleStore

log = logging.getLogger("fany_rules.runner")


@runtime_checkable
class AuditBus(Protocol):
    """Sink for rule-firing audit events (consumed by AGENTS_08)."""

    def publish(self, event: dict[str, Any]) -> None: ...


class NullAuditBus:
    """No-op bus for hermetic tests (no live Redis)."""

    def publish(self, event: dict[str, Any]) -> None:
        return None


class RedisStreamAuditBus:
    """Publishes audit events to a Redis stream (production).

    AGENTS_08 subscribes to the same stream; this is the bidirectional event
    bus described in EXEC.md Wave 4. Constructed lazily so the service boots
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


@runtime_checkable
class FeedbackStream(Protocol):
    """Sink for feedback.received events (AGENTS_08 -> AGENTS_04)."""

    def publish(self, payload: dict[str, Any]) -> None: ...


class NullFeedbackStream:
    def publish(self, payload: dict[str, Any]) -> None:
        return None


class RedisFeedbackStream(RedisStreamAuditBus):
    """Publishes ``feedback.received`` to a Redis stream."""

    def __init__(self, redis_url: str, stream: str = "fany:feedback") -> None:
        super().__init__(redis_url, stream=stream)


class RulesRunner:
    """Orchestrates rule evaluation + audit emission.

    The runner is the single entry point for both the HTTP API and the Redis
    stream subscriber (which calls back into the feedback endpoint). Keeping
    one runner means there is no direct HTTP from AGENTS_08 to AGENTS_04:
    both paths go through here.
    """

    def __init__(
        self,
        store: RuleStore,
        engine: Engine | None = None,
        audit_bus: AuditBus | None = None,
        feedback_stream: FeedbackStream | None = None,
    ) -> None:
        self.store = store
        self.engine = engine or Engine(store)
        self.audit_bus: AuditBus = audit_bus or NullAuditBus()
        self.feedback_stream: FeedbackStream = feedback_stream or NullFeedbackStream()

    def run(self, deal_id: str, graph_slice: dict[str, Any]) -> RunResult:
        """Evaluate the active release against ``graph_slice`` + emit audit."""
        result = self.engine.run(deal_id, graph_slice)
        for event in result.audit_events:
            event_dict = event.to_dict()
            event_dict["deal_id"] = deal_id
            self.audit_bus.publish(event_dict)
        return result

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:
        """Persist feedback, publish ``feedback.received``, return the record."""
        record = self.store.record_feedback(req)
        self.feedback_stream.publish(
            {
                "event": "feedback.received",
                "rule_id": record.rule_id,
                "rule_version": record.rule_version,
                "decision": record.decision,
                "reason": record.reason,
                "analyst_id": record.analyst_id,
                "deal_id": record.deal_id,
                "new_rule_version": record.new_rule_version,
                "ts": record.ts,
            }
        )
        return record
