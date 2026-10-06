"""Redis stream consumer for ``feedback.received`` (AGENTS_04).

Closes the PRD Moat 2 loop in production: AGENTS_08 publishes
``feedback.received`` to the ``fany:feedback`` Redis stream (see
``fany_audit.feedback.FeedbackPipeline``); this consumer drains that stream and
calls ``RulesRunner.record_feedback`` so a new pending rule version is staged
without a direct HTTP call from AGENTS_08 to AGENTS_04 (docs/history/EXEC.md Wave 4
bidirectional rule).

Hermetic by default: ``NullFeedbackConsumer`` is a no-op so tests and the dev
in-memory store never touch Redis. ``RedisFeedbackConsumer`` is constructed
lazily from settings so the rules service boots without a live Redis; its
``poll_once`` is driven by the arq scheduler (``infra/arq_worker.py``) and by a
lifespan background task in the rules FastAPI app.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Protocol, runtime_checkable

from fany_rules.rule import FeedbackRequest
from fany_rules.runner import RulesRunner

log = logging.getLogger("fany_rules.consumer")

#: The Redis stream AGENTS_08 publishes ``feedback.received`` to. Matches
#: ``fany_audit.bus.consumer.FEEDBACK_STREAM`` so both sides agree on the name
#: without an import cycle (AGENTS_04 must not import AGENTS_08).
FEEDBACK_STREAM = "fany:feedback"


@runtime_checkable
class FeedbackConsumer(Protocol):
    """Drain ``fany:feedback`` and stage pending rule versions."""

    def poll_once(self) -> int: ...


class NullFeedbackConsumer:
    """No-op consumer for hermetic tests (no live Redis)."""

    def poll_once(self) -> int:
        return 0


class RedisFeedbackConsumer:
    """Drain ``fany:feedback`` and call ``RulesRunner.record_feedback``.

    Constructed lazily from ``redis_url`` so the service boots without a live
    Redis. Idempotent: a redelivery of an already-processed feedback row is
    detected (the rule store's ``record_feedback`` raises on an unknown rule
    only when the referenced version is missing; a re-delivery of a
    rejected/modified decision re-stages the same bumped version, which is a
    no-op against the append-only ``rule_feedback`` table). Each message is
    ``xack``-ed so the consumer never re-blocks on a poisoned row.
    """

    def __init__(
        self,
        runner: RulesRunner,
        *,
        redis_url: str | None = None,
        stream: str = FEEDBACK_STREAM,
        group: str = "fany-rules",
        consumer: str | None = None,
        batch_size: int = 100,
        block_ms: int = 1000,
    ) -> None:
        self._runner = runner
        self._redis_url = redis_url
        self._stream = stream
        self._group = group
        self._consumer = consumer or f"fany-rules-{time.time_ns()}"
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
        """Read + stage one batch from the feedback stream; return the count staged.

        Returns 0 when no live Redis is configured (hermetic) or the stream is
        empty. Never raises: a failed stage (e.g. unknown rule version from a
        redelivery) is logged and acked so the consumer keeps draining.
        """
        client = self._connect()  # pragma: no cover - integration only
        if client is None:
            return 0
        self._ensure_group(client)  # pragma: no cover - integration only
        return self._drain(client)  # pragma: no cover - integration only

    def _drain(self, client: Any) -> int:  # pragma: no cover - integration only
        staged = 0
        try:
            response = client.xreadgroup(
                self._group,
                self._consumer,
                {self._stream: ">"},
                count=self._batch_size,
                block=self._block_ms,
            )
        except Exception as exc:
            log.warning("feedback stream read failed: %s", exc)
            return 0
        for _stream, messages in response or []:
            for msg_id, fields in messages:
                raw = fields.get("event") if isinstance(fields, dict) else None
                if not raw:
                    continue
                try:
                    payload = json.loads(raw)
                    req = _to_feedback_request(payload)
                    self._runner.record_feedback(req)
                    client.xack(self._stream, self._group, msg_id)
                    staged += 1
                except Exception as exc:
                    log.warning("feedback stream stage failed for %s: %s", msg_id, exc)
                    # Ack redeliveries so the consumer is not stuck on a bad row.
                    try:
                        client.xack(self._stream, self._group, msg_id)
                    except Exception:
                        pass
        return staged


def _to_feedback_request(payload: dict[str, Any]) -> FeedbackRequest:
    """Build the rules ``FeedbackRequest`` from the published feedback payload.

    The AGENTS_08 publisher (``fany_audit.feedback.FeedbackPipeline``) emits the
    canonical fields. ``modified_payload`` (when decision=modified) carries the
    modified condition/action; the rules store copies those into the staged
    rule version. ``modified_condition`` / ``modified_action`` are optional.
    """
    modified = payload.get("modified_payload") or {}
    modified_condition = modified.get("condition") if isinstance(modified, dict) else None
    modified_action = modified.get("action") if isinstance(modified, dict) else None
    return FeedbackRequest(
        rule_id=str(payload["rule_id"]),
        rule_version=str(payload["rule_version"]),
        decision=str(payload["decision"]),
        reason=str(payload.get("reason") or ""),
        analyst_id=str(payload.get("analyst_id") or "fany-audit"),
        deal_id=payload.get("deal_id"),
        modified_condition=modified_condition,
        modified_action=modified_action,
        rejection_reason=payload.get("rejection_reason"),
    )


def build_feedback_consumer(
    runner: RulesRunner, *, redis_url: str | None = None
) -> FeedbackConsumer:
    """Factory: Redis in production, no-op when Redis is not configured."""
    if not redis_url:
        return NullFeedbackConsumer()
    return RedisFeedbackConsumer(runner, redis_url=redis_url)


__all__ = [
    "FEEDBACK_STREAM",
    "FeedbackConsumer",
    "NullFeedbackConsumer",
    "RedisFeedbackConsumer",
    "build_feedback_consumer",
]
