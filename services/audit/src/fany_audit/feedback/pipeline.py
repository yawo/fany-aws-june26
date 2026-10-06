"""Practitioner feedback pipeline (AGENTS_08).

``POST /feedback`` is the AGENTS_08-owned endpoint that closes the
practitioner feedback loop (PRD Moat 2: "Every output needs a structured
feedback pathway where an analyst can mark an adjustment as confirmed,
rejected, or modified with a reason").

The pipeline:
  1. Validate + persist a :class:`FeedbackRecord` (auditable: who, when, reason).
  2. Publish ``feedback.received`` to the Redis stream ``fany:feedback`` so
     AGENTS_04 subscribes and stages a new pending rule version (no direct
     HTTP from AGENTS_08 -> AGENTS_04; docs/history/EXEC.md Wave 4 bidirectional rule).
  3. Write an audit row for the feedback itself (the feedback is auditable:
     AGENTS_08 success criterion + EU AI Act record-keeping).

``GET /feedback/pending`` returns the review queue (status=pending).
``GET /feedback`` returns the full list for a deal/rule.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fany_config import (
    AuditEvent,
    AuditEventType,
    FeedbackRecord,
    FeedbackRequest,
)

from fany_audit.bus import FeedbackStream
from fany_audit.store import AuditStore

log = logging.getLogger("fany_audit.feedback")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class FeedbackPipeline:
    """Orchestrates feedback persistence + event publishing + audit row."""

    def __init__(
        self,
        store: AuditStore,
        feedback_stream: FeedbackStream | None = None,
        *,
        actor: str = "fany-audit",
        rules_version: str | None = None,
    ) -> None:
        self._store = store
        self._stream = feedback_stream
        self._actor = actor
        self._rules_version = rules_version

    def submit(self, request: FeedbackRequest) -> FeedbackRecord:
        """Persist feedback, publish ``feedback.received``, write audit row."""
        record = self._store.record_feedback(request)

        # 1. Publish feedback.received (AGENTS_04 subscribes; no direct HTTP).
        if self._stream is not None:
            payload: dict[str, Any] = {
                "event": "feedback.received",
                "feedback_ulid": record.ulid,
                "target_ulid": record.target_ulid,
                "decision": record.decision.value,
                "reason": record.reason,
                "analyst_id": record.analyst_id,
                "deal_id": record.deal_id,
                "rule_id": record.rule_id,
                "rule_version": record.rule_version,
                "modified_payload": request.modified_payload,
                "rejection_reason": record.rejection_reason,
                "ts": record.ts,
            }
            try:
                self._stream.publish(payload)
            except Exception as exc:
                log.warning("feedback stream publish failed: %s", exc)

        # 2. Write the audit row for the feedback itself (auditable feedback).
        audit = AuditEvent(
            ts=record.ts,
            event=AuditEventType.FEEDBACK_RECEIVED,
            actor=self._actor,
            deal_id=record.deal_id,
            rules_version=record.rule_version or self._rules_version,
            input_ref=record.target_ulid,
            output_ref=record.ulid,
            source_refs=[record.target_ulid] if record.target_ulid else [],
            confidence=None,
            extra={
                "feedback_ulid": record.ulid,
                "decision": record.decision.value,
                "reason": record.reason,
                "analyst_id": record.analyst_id,
                "rule_id": record.rule_id,
                "rule_version": record.rule_version,
                "status": record.status,
                "rejection_reason": record.rejection_reason,
            },
        )
        try:
            self._store.append(audit)
        except Exception as exc:
            log.warning("feedback audit append failed: %s", exc)

        return record

    def pending(self, *, deal_id: str | None = None) -> list[FeedbackRecord]:
        return self._store.list_feedback(status="pending", deal_id=deal_id)

    def all(
        self, *, deal_id: str | None = None, rule_id: str | None = None
    ) -> list[FeedbackRecord]:
        records = self._store.list_feedback(deal_id=deal_id)
        if rule_id is not None:
            records = [r for r in records if r.rule_id == rule_id]
        return records

    def mark_processed(self, ulid: str, new_rule_version: str | None) -> FeedbackRecord | None:
        return self._store.mark_feedback_processed(ulid, new_rule_version)


__all__ = ["FeedbackPipeline"]
