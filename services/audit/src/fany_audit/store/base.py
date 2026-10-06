"""Append-only audit trail store protocol + backends (AGENTS_08).

The store is the persistence layer behind ``GET /audit/events``,
``GET /audit/trace/{entity_ulid}``, and ``POST /audit/export``. It is
**append-only**: a second write with the same ``ulid`` is rejected (AGENTS_08
success criterion + EU AI Act record-keeping posture). Corrections are new
rows referencing the prior via ``extra.corrects``.

Two backends:
  - :class:`InMemoryAuditStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresAuditStore` — production (schema in ``infra/init/audit_schema.sql``;
    constructed lazily so the service boots without the container).

The store also persists feedback rows (:class:`FeedbackRecord`) and exposes a
pending-feedback queue for ``GET /feedback/pending``.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from fany_config import (
    AuditEvent,
    AuditEventType,
    FeedbackDecision,
    FeedbackRecord,
    FeedbackRequest,
)

log = logging.getLogger("fany_audit.store")


def _now() -> str:
    return datetime.now(UTC).isoformat()


@runtime_checkable
class AuditStore(Protocol):
    """Append-only audit trail + feedback store."""

    def append(self, event: AuditEvent) -> None: ...

    def get(self, ulid: str) -> AuditEvent | None: ...

    def exists(self, ulid: str) -> bool: ...

    def list_events(
        self,
        *,
        deal_id: str | None = None,
        since: str | None = None,
        event_type: str | None = None,
        actor: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]: ...

    def count(
        self,
        *,
        deal_id: str | None = None,
    ) -> int: ...

    def events_for_entity(self, entity_ulid: str) -> list[AuditEvent]: ...

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord: ...

    def list_feedback(
        self, *, status: str | None = None, deal_id: str | None = None
    ) -> list[FeedbackRecord]: ...

    def mark_feedback_processed(
        self, ulid: str, new_rule_version: str | None
    ) -> FeedbackRecord | None: ...

    def close(self) -> None: ...


class DuplicateAuditEventError(ValueError):
    """Raised when a second write with the same ``ulid`` is attempted.

    Append-only enforcement (AGENTS_08 success criterion: "a second write with
    the same ``ulid`` is rejected"). The store layer rejects before the row is
    written; the postgres backend additionally enforces it via PRIMARY KEY.
    """


def _event_row(event: AuditEvent) -> dict[str, Any]:
    """Stable canonical row dict (mirrors the postgres column set)."""
    return {
        "ulid": event.ulid,
        "ts": event.ts,
        "event": event.event.value if isinstance(event.event, AuditEventType) else str(event.event),
        "actor": event.actor,
        "deal_id": event.deal_id,
        "schema_version": event.schema_version,
        "rules_version": event.rules_version,
        "extractor_version": event.extractor_version,
        "agent_version": event.agent_version,
        "input_ref": event.input_ref,
        "output_ref": event.output_ref,
        "source_refs": list(event.source_refs),
        "confidence": event.confidence,
        "extra": dict(event.extra),
        "payload": event.to_audit_row(),
    }


class InMemoryAuditStore:
    """Process-local append-only store for tests + dev.

    Thread-safe so the audit consumer + the HTTP API can write concurrently.
    Enforces append-only (duplicate ``ulid`` rejected) + indexes entities for
    the provenance trace.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []
        self._by_ulid: dict[str, dict[str, Any]] = {}
        self._by_deal: dict[str, list[int]] = {}
        self._by_entity: dict[str, list[int]] = {}
        self._feedback: list[FeedbackRecord] = []
        self._feedback_by_ulid: dict[str, int] = {}

    def append(self, event: AuditEvent) -> None:
        with self._lock:
            if event.ulid in self._by_ulid:
                raise DuplicateAuditEventError(
                    f"audit event {event.ulid!r} already exists (append-only)"
                )
            row = _event_row(event)
            idx = len(self._events)
            self._events.append(row)
            self._by_ulid[event.ulid] = row
            if event.deal_id:
                self._by_deal.setdefault(event.deal_id, []).append(idx)
            for ref in {event.input_ref, event.output_ref, *event.source_refs}:
                if ref:
                    self._by_entity.setdefault(ref, []).append(idx)
            log.debug("appended audit event %s (%s)", event.ulid, row["event"])

    def get(self, ulid: str) -> AuditEvent | None:
        with self._lock:
            row = self._by_ulid.get(ulid)
            if row is None:
                return None
            return _row_to_event(row)

    def exists(self, ulid: str) -> bool:
        with self._lock:
            return ulid in self._by_ulid

    def list_events(
        self,
        *,
        deal_id: str | None = None,
        since: str | None = None,
        event_type: str | None = None,
        actor: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]:
        with self._lock:
            rows = list(self._events)
        filtered = [
            r
            for r in rows
            if (deal_id is None or r["deal_id"] == deal_id)
            and (since is None or r["ts"] > since)
            and (event_type is None or r["event"] == event_type)
            and (actor is None or r["actor"] == actor)
        ]
        filtered.sort(key=lambda r: (r["ts"], r["ulid"]))
        page = filtered[offset : offset + limit]
        return [_row_to_event(r) for r in page]

    def count(self, *, deal_id: str | None = None) -> int:
        with self._lock:
            if deal_id is None:
                return len(self._events)
            return sum(1 for r in self._events if r["deal_id"] == deal_id)

    def events_for_entity(self, entity_ulid: str) -> list[AuditEvent]:
        with self._lock:
            idxs = sorted(self._by_entity.get(entity_ulid, []))
            rows = [self._events[i] for i in idxs]
        rows.sort(key=lambda r: (r["ts"], r["ulid"]))
        return [_row_to_event(r) for r in rows]

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:
        with self._lock:
            record = FeedbackRecord(
                target_ulid=req.target_ulid,
                decision=req.decision,
                reason=req.reason,
                analyst_id=req.analyst_id,
                deal_id=req.deal_id,
                rule_id=req.rule_id,
                rule_version=req.rule_version,
                ts=_now(),
                status="pending",
                rejection_reason=req.rejection_reason,
            )
            self._feedback.append(record)
            self._feedback_by_ulid[record.ulid] = len(self._feedback) - 1
            return record

    def list_feedback(
        self, *, status: str | None = None, deal_id: str | None = None
    ) -> list[FeedbackRecord]:
        with self._lock:
            records = list(self._feedback)
        filtered = [
            r
            for r in records
            if (status is None or r.status == status) and (deal_id is None or r.deal_id == deal_id)
        ]
        filtered.sort(key=lambda r: r.ts)
        return filtered

    def mark_feedback_processed(
        self, ulid: str, new_rule_version: str | None
    ) -> FeedbackRecord | None:
        with self._lock:
            idx = self._feedback_by_ulid.get(ulid)
            if idx is None:
                return None
            record = self._feedback[idx]
            updated = record.model_copy(
                update={
                    "status": "processed",
                    "new_rule_version": new_rule_version or record.new_rule_version,
                }
            )
            self._feedback[idx] = updated
            return updated

    def close(self) -> None:
        with self._lock:
            self._events.clear()
            self._by_ulid.clear()
            self._by_deal.clear()
            self._by_entity.clear()
            self._feedback.clear()
            self._feedback_by_ulid.clear()


def _row_to_event(row: dict[str, Any]) -> AuditEvent:
    """Reconstruct an :class:`AuditEvent` from a stored row.

    ``payload`` holds the full model dump; the indexed columns are duplicates
    for query performance. We validate back through the model so the returned
    object is the canonical envelope.
    """
    payload = dict(row.get("payload") or {})
    if not payload:
        # Backfill from the indexed columns if payload was not stored.
        payload = {
            k: row.get(k)
            for k in (
                "ulid",
                "ts",
                "event",
                "actor",
                "deal_id",
                "schema_version",
                "rules_version",
                "extractor_version",
                "agent_version",
                "input_ref",
                "output_ref",
                "source_refs",
                "confidence",
                "extra",
            )
        }
    return AuditEvent.model_validate(payload)


class PostgresAuditStore:
    """Production audit store backed by postgres (AGENTS_08).

    Constructed lazily from the ``POSTGRES_DSN`` so the service boots without a
    live postgres (the API falls back to the in-memory store in dev). Schema
    lives in ``infra/init/audit_schema.sql``; all writes are INSERT-only
    (append-only). The duplicate-ULID rejection is enforced by the PRIMARY KEY
    on ``audit_events.ulid``; the store layer raises
    :class:`DuplicateAuditEventError` so callers see the same error shape as the
    in-memory backend.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def append(self, event: AuditEvent) -> None:  # pragma: no cover - integration only
        conn = self._connect()
        row = _event_row(event)
        with conn.cursor() as cur:
            try:
                cur.execute(
                    """INSERT INTO audit_events
                       (ulid, ts, event, actor, deal_id, schema_version,
                        rules_version, extractor_version, agent_version,
                        input_ref, output_ref, source_refs, confidence, extra, payload)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (
                        row["ulid"],
                        row["ts"],
                        row["event"],
                        row["actor"],
                        row["deal_id"],
                        row["schema_version"],
                        row["rules_version"],
                        row["extractor_version"],
                        row["agent_version"],
                        row["input_ref"],
                        row["output_ref"],
                        json.dumps(row["source_refs"]),
                        row["confidence"],
                        json.dumps(row["extra"]),
                        json.dumps(row["payload"]),
                    ),
                )
                conn.commit()
            except Exception as exc:
                conn.rollback()
                if "duplicate key" in str(exc).lower() or "primary key" in str(exc).lower():
                    raise DuplicateAuditEventError(
                        f"audit event {event.ulid!r} already exists (append-only)"
                    ) from exc
                raise

    def get(self, ulid: str) -> AuditEvent | None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT payload FROM audit_events WHERE ulid = %s", (ulid,))
            row = cur.fetchone()
        if row is None:
            return None
        return AuditEvent.model_validate(row[0])

    def exists(self, ulid: str) -> bool:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM audit_events WHERE ulid = %s", (ulid,))
            return cur.fetchone() is not None

    def list_events(
        self,
        *,
        deal_id: str | None = None,
        since: str | None = None,
        event_type: str | None = None,
        actor: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEvent]:  # pragma: no cover - integration only
        conn = self._connect()
        clauses: list[str] = []
        params: list[Any] = []
        if deal_id is not None:
            clauses.append("deal_id = %s")
            params.append(deal_id)
        if since is not None:
            clauses.append("ts > %s")
            params.append(since)
        if event_type is not None:
            clauses.append("event = %s")
            params.append(event_type)
        if actor is not None:
            clauses.append("actor = %s")
            params.append(actor)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params += [limit, offset]
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT payload FROM audit_events{where} ORDER BY ts DESC, ulid DESC LIMIT %s OFFSET %s",
                params,
            )
            rows = cur.fetchall()
        return [AuditEvent.model_validate(r[0]) for r in rows]

    def count(self, *, deal_id: str | None = None) -> int:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            if deal_id is None:
                cur.execute("SELECT COUNT(*) FROM audit_events")
            else:
                cur.execute("SELECT COUNT(*) FROM audit_events WHERE deal_id = %s", (deal_id,))
            return int(cur.fetchone()[0])

    def events_for_entity(self, entity_ulid: str) -> list[AuditEvent]:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT payload FROM audit_events
                   WHERE input_ref = %s OR output_ref = %s OR source_refs @> %s
                   ORDER BY ts ASC, ulid ASC""",
                (entity_ulid, entity_ulid, json.dumps([entity_ulid])),
            )
            rows = cur.fetchall()
        return [AuditEvent.model_validate(r[0]) for r in rows]

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:  # pragma: no cover
        conn = self._connect()
        record = FeedbackRecord(
            target_ulid=req.target_ulid,
            decision=req.decision,
            reason=req.reason,
            analyst_id=req.analyst_id,
            deal_id=req.deal_id,
            rule_id=req.rule_id,
            rule_version=req.rule_version,
            ts=_now(),
            status="pending",
            rejection_reason=req.rejection_reason,
        )
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO audit_feedback
                   (ulid, target_ulid, decision, reason, analyst_id, deal_id,
                    rule_id, rule_version, ts, new_rule_version, status, rejection_reason)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    record.ulid,
                    record.target_ulid,
                    record.decision.value,
                    record.reason,
                    record.analyst_id,
                    record.deal_id,
                    record.rule_id,
                    record.rule_version,
                    record.ts,
                    record.new_rule_version,
                    record.status,
                    record.rejection_reason.value if record.rejection_reason else None,
                ),
            )
            conn.commit()
        return record

    def list_feedback(
        self, *, status: str | None = None, deal_id: str | None = None
    ) -> list[FeedbackRecord]:  # pragma: no cover
        conn = self._connect()
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            clauses.append("status = %s")
            params.append(status)
        if deal_id is not None:
            clauses.append("deal_id = %s")
            params.append(deal_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT ulid, target_ulid, decision, reason, analyst_id, deal_id, "
                f"rule_id, rule_version, ts, new_rule_version, status, rejection_reason "
                f"FROM audit_feedback{where} ORDER BY ts ASC",
                params,
            )
            rows = cur.fetchall()
        return [
            FeedbackRecord(
                ulid=r[0],
                target_ulid=r[1],
                decision=FeedbackDecision(r[2]),
                reason=r[3],
                analyst_id=r[4],
                deal_id=r[5],
                rule_id=r[6],
                rule_version=r[7],
                ts=r[8],
                new_rule_version=r[9],
                status=r[10],
                rejection_reason=r[11],
            )
            for r in rows
        ]

    def mark_feedback_processed(
        self, ulid: str, new_rule_version: str | None
    ) -> FeedbackRecord | None:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE audit_feedback SET status = 'processed',
                       new_rule_version = COALESCE(%s, new_rule_version)
                   WHERE ulid = %s RETURNING ulid, target_ulid, decision, reason,
                       analyst_id, deal_id, rule_id, rule_version, ts, new_rule_version, status""",
                (new_rule_version, ulid),
            )
            r = cur.fetchone()
            conn.commit()
        if r is None:
            return None
        return FeedbackRecord(
            ulid=r[0],
            target_ulid=r[1],
            decision=FeedbackDecision(r[2]),
            reason=r[3],
            analyst_id=r[4],
            deal_id=r[5],
            rule_id=r[6],
            rule_version=r[7],
            ts=r[8],
            new_rule_version=r[9],
            status=r[10],
        )

    def close(self) -> None:  # pragma: no cover - integration only
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> AuditStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_04).
    """
    if use_memory or not dsn:
        return InMemoryAuditStore()
    return PostgresAuditStore(dsn)


__all__ = [
    "AuditStore",
    "DuplicateAuditEventError",
    "InMemoryAuditStore",
    "PostgresAuditStore",
    "build_store",
]
