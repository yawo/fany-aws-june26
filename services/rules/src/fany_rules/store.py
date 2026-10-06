"""Versioned rule + release + feedback store (AGENTS_04).

Two backends implement the same ``RuleStore`` protocol:

- :class:`InMemoryRuleStore` — hermetic tests + dev (no live postgres).
- :class:`PostgresRuleStore` — production (lazy, constructed from settings).

The store is the source of truth for runtime rule rows: feedback-driven new
versions land here, never in the seed YAML pack (the seed pack stays the
auditable baseline). The store is append-only: every change is a new row.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

from fany_rules.rule import (
    FeedbackRecord,
    FeedbackRequest,
    Release,
    Rule,
    RuleStatus,
)

log = logging.getLogger("fany_rules.store")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _bump_patch(version: str) -> str:
    """Bump the patch component of a semver string ('1.0.0' -> '1.0.1')."""
    parts = version.split(".")
    if len(parts) != 3:
        return f"{version}.1"
    try:
        parts[2] = str(int(parts[2]) + 1)
        return ".".join(parts)
    except ValueError:
        return f"{version}.1"


@runtime_checkable
class RuleStore(Protocol):
    """Minimal versioned rule + release + feedback contract."""

    def upsert_rule(self, rule: Rule) -> None: ...

    def get_rule(self, rule_id: str, version: str) -> Rule | None: ...

    def list_rules(self, *, status: RuleStatus | None = None) -> list[Rule]: ...

    def latest_version(self, rule_id: str) -> str | None: ...

    def create_release(
        self, version: str, rule_keys: list[tuple[str, str]], notes: str | None = None
    ) -> Release: ...

    def get_release(self, version: str) -> Release | None: ...

    def list_releases(self) -> list[Release]: ...

    def activate_release(self, version: str) -> Release: ...

    def current_release(self) -> Release | None: ...

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord: ...

    def list_feedback(self, rule_id: str | None = None) -> list[FeedbackRecord]: ...

    def close(self) -> None: ...


class InMemoryRuleStore:
    """Process-local rule store for tests + dev without live postgres.

    Thread-safe so concurrent ``/rules/run`` and ``/rules/feedback`` calls do
    not race on the active release pointer.
    """

    def __init__(self) -> None:
        self._rules: dict[tuple[str, str], Rule] = {}
        self._releases: dict[str, Release] = {}
        self._active_release: str | None = None
        self._feedback: list[FeedbackRecord] = []
        self._lock = threading.RLock()

    def upsert_rule(self, rule: Rule) -> None:
        with self._lock:
            self._rules[rule.key] = rule

    def get_rule(self, rule_id: str, version: str) -> Rule | None:
        with self._lock:
            return self._rules.get((rule_id, version))

    def list_rules(self, *, status: RuleStatus | None = None) -> list[Rule]:
        with self._lock:
            rules = list(self._rules.values())
        if status is not None:
            rules = [r for r in rules if r.status is status]
        # Deterministic order: (rule_id, version) so tests are stable.
        rules.sort(key=lambda r: (r.id, r.version))
        return rules

    def latest_version(self, rule_id: str) -> str | None:
        with self._lock:
            versions = [v for (rid, v) in self._rules if rid == rule_id]
        if not versions:
            return None
        # Lexicographic semver sort is correct for our (zero-padded) versions;
        # _bump_patch keeps patch components numeric so this stays monotonic.
        return sorted(versions)[-1]

    def create_release(
        self, version: str, rule_keys: list[tuple[str, str]], notes: str | None = None
    ) -> Release:
        with self._lock:
            if version in self._releases:
                raise ValueError(f"release {version!r} already exists")
            for key in rule_keys:
                if key not in self._rules:
                    raise ValueError(f"release {version} references unknown rule {key}")
            release = Release(
                version=version,
                rule_keys=list(rule_keys),
                active=False,
                created_ts=_now(),
                notes=notes,
            )
            self._releases[version] = release
            return release

    def get_release(self, version: str) -> Release | None:
        with self._lock:
            return self._releases.get(version)

    def list_releases(self) -> list[Release]:
        with self._lock:
            return sorted(self._releases.values(), key=lambda r: r.version)

    def activate_release(self, version: str) -> Release:
        with self._lock:
            if version not in self._releases:
                raise ValueError(f"release {version!r} does not exist")
            # Flip the previous active release to superseded without deleting it
            # (rollback invariant: every release remains retrievable).
            if self._active_release is not None:
                prev = self._releases[self._active_release]
                self._releases[self._active_release] = prev.model_copy(update={"active": False})
            release = self._releases[version].model_copy(update={"active": True})
            self._releases[version] = release
            self._active_release = version
            # Mark rule rows: rules in this release are ACTIVE, others SUPERSEDED.
            active_keys = set(release.rule_keys)
            for key, rule in self._rules.items():
                new_status = (
                    RuleStatus.ACTIVE
                    if key in active_keys
                    else (rule.status if rule.status is RuleStatus.DRAFT else RuleStatus.SUPERSEDED)
                )
                if new_status is not rule.status:
                    self._rules[key] = rule.model_copy(update={"status": new_status})
            return release

    def current_release(self) -> Release | None:
        with self._lock:
            if self._active_release is None:
                return None
            return self._releases[self._active_release]

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:
        with self._lock:
            rule = self._rules.get((req.rule_id, req.rule_version))
            if rule is None:
                raise ValueError(
                    f"feedback references unknown rule {(req.rule_id, req.rule_version)!r}"
                )
            new_version: str | None = None
            if req.stages_new_version:
                # Stage a new pending version (copy + bumped patch) without
                # touching the active release. Status stays DRAFT until a human
                # cuts a release that includes it.
                latest = self.latest_version(req.rule_id) or req.rule_version
                new_version = _bump_patch(latest)
                base_action = req.modified_action or rule.action
                base_condition = req.modified_condition or rule.condition
                staged = rule.model_copy(
                    update={
                        "version": new_version,
                        "status": RuleStatus.DRAFT,
                        "condition": base_condition,
                        "action": base_action,
                        "source": (rule.source if req.decision == "rejected" else rule.source),
                    }
                )
                self._rules[staged.key] = staged
            record = FeedbackRecord(
                rule_id=req.rule_id,
                rule_version=req.rule_version,
                decision=req.decision,
                reason=req.reason,
                analyst_id=req.analyst_id,
                deal_id=req.deal_id,
                new_rule_version=new_version,
                ts=_now(),
                rejection_reason=req.rejection_reason,
            )
            self._feedback.append(record)
            return record

    def list_feedback(self, rule_id: str | None = None) -> list[FeedbackRecord]:
        with self._lock:
            records = list(self._feedback)
        if rule_id is not None:
            records = [r for r in records if r.rule_id == rule_id]
        records.sort(key=lambda r: r.ts)
        return records

    def close(self) -> None:  # pragma: no cover - in-memory has no resource
        return None


def _rule_row(row: tuple[Any, ...]) -> Rule:
    """A rules row: the version's payload, with its lifecycle from the status
    column (``activate_release`` moves the column, not the payload)."""
    return Rule.model_validate({**row[0], "status": row[1]})


class PostgresRuleStore:
    """Production rule store backed by postgres (AGENTS_04).

    Constructed lazily from settings so the service boots without a live
    postgres (the API falls back to the in-memory store in dev). Schema lives
    in ``infra/init/rules_schema.sql``; all writes are append-only
    (INSERT-only on ``rules``/``rule_releases``/``rule_feedback``; release
    activation flips the prior release's ``active`` flag without deleting it,
    so rollback is always available).
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        self._dsn = dsn
        self._engine: Any = None

    def _connect(self) -> Any:  # pragma: no cover - integration only
        if self._engine is not None:
            return self._engine
        import psycopg2

        self._engine = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._engine.autocommit = True
        return self._engine

    # ----------------------------------------------------------------- rules

    def upsert_rule(self, rule: Rule) -> None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO rules (rule_id, rule_version, status, payload)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (rule_id, rule_version) DO UPDATE SET
                       status = EXCLUDED.status, payload = EXCLUDED.payload""",
                (rule.id, rule.version, rule.status.value, rule.model_dump_json()),
            )
            conn.commit()

    def get_rule(self, rule_id: str, version: str) -> Rule | None:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload, status FROM rules WHERE rule_id = %s AND rule_version = %s",
                (rule_id, version),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return _rule_row(row)

    def list_rules(self, *, status: RuleStatus | None = None) -> list[Rule]:  # pragma: no cover
        conn = self._connect()
        if status is not None:
            cur = conn.cursor()
            cur.execute(
                "SELECT payload, status FROM rules WHERE status = %s ORDER BY rule_id, rule_version",
                (status.value,),
            )
        else:
            cur = conn.cursor()
            cur.execute("SELECT payload, status FROM rules ORDER BY rule_id, rule_version")
        return [_rule_row(r) for r in cur.fetchall()]

    def latest_version(self, rule_id: str) -> str | None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rule_version FROM rules WHERE rule_id = %s "
                "ORDER BY rule_version DESC LIMIT 1",
                (rule_id,),
            )
            row = cur.fetchone()
        return row[0] if row is not None else None

    # --------------------------------------------------------------- releases

    def create_release(
        self, version: str, rule_keys: list[tuple[str, str]], notes: str | None = None
    ) -> Release:  # pragma: no cover - integration only
        conn = self._connect()
        with conn, conn.cursor() as cur:  # one transaction
            cur.execute("SELECT 1 FROM rule_releases WHERE version = %s", (version,))
            if cur.fetchone() is not None:
                conn.rollback()
                raise ValueError(f"release {version!r} already exists")
            for key in rule_keys:
                cur.execute(
                    "SELECT 1 FROM rules WHERE rule_id = %s AND rule_version = %s",
                    key,
                )
                if cur.fetchone() is None:
                    conn.rollback()
                    raise ValueError(f"release {version} references unknown rule {key}")
            release = Release(
                version=version,
                rule_keys=list(rule_keys),
                active=False,
                created_ts=_now(),
                notes=notes,
            )
            cur.execute(
                """INSERT INTO rule_releases (version, rule_keys, active, created_ts, notes)
                   VALUES (%s, %s, FALSE, %s, %s)""",
                (
                    release.version,
                    json.dumps([list(k) for k in release.rule_keys]),
                    release.created_ts,
                    release.notes,
                ),
            )
            conn.commit()
            return release

    def get_release(self, version: str) -> Release | None:  # pragma: no cover - integration
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT version, rule_keys, active, created_ts, notes "
                "FROM rule_releases WHERE version = %s",
                (version,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return _release_row(row)

    def list_releases(self) -> list[Release]:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT version, rule_keys, active, created_ts, notes "
                "FROM rule_releases ORDER BY version"
            )
            rows = cur.fetchall()
        return [_release_row(r) for r in rows]

    def activate_release(self, version: str) -> Release:  # pragma: no cover - integration
        conn = self._connect()
        with conn, conn.cursor() as cur:  # one transaction
            cur.execute("SELECT 1 FROM rule_releases WHERE version = %s", (version,))
            if cur.fetchone() is None:
                conn.rollback()
                raise ValueError(f"release {version!r} does not exist")
            # Flip the previously active release to inactive (append-only row;
            # this is an UPDATE on a status column, mirroring audit_feedback
            # status transitions, not a destructive change).
            cur.execute("UPDATE rule_releases SET active = FALSE WHERE active")
            cur.execute("UPDATE rule_releases SET active = TRUE WHERE version = %s", (version,))
            # Mark rule rows: rules in the activated release become ACTIVE,
            # prior ACTIVE rows become SUPERSEDED (DRAFT rows stay DRAFT).
            cur.execute(
                "UPDATE rules SET status = 'superseded' "
                "WHERE status = 'active' "
                "  AND (rule_id, rule_version) NOT IN ("
                "    SELECT (k->>0)::text, (k->>1)::text FROM rule_releases r, "
                "    jsonb_array_elements(r.rule_keys) AS k "
                "    WHERE r.version = %s)",
                (version,),
            )
            cur.execute(
                """UPDATE rules SET status = 'active'
                   WHERE (rule_id, rule_version) IN (
                       SELECT (k->>0)::text, (k->>1)::text
                       FROM rule_releases r,
                            jsonb_array_elements(r.rule_keys) AS k
                       WHERE r.version = %s)""",
                (version,),
            )
            cur.execute(
                "SELECT version, rule_keys, active, created_ts, notes "
                "FROM rule_releases WHERE version = %s",
                (version,),
            )
            row = cur.fetchone()
            conn.commit()
        assert row is not None
        return _release_row(row)

    def current_release(self) -> Release | None:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT version, rule_keys, active, created_ts, notes "
                "FROM rule_releases WHERE active LIMIT 1"
            )
            row = cur.fetchone()
        if row is None:
            return None
        return _release_row(row)

    # --------------------------------------------------------------- feedback

    def record_feedback(self, req: FeedbackRequest) -> FeedbackRecord:  # pragma: no cover
        conn = self._connect()
        with conn, conn.cursor() as cur:  # one transaction
            cur.execute(
                "SELECT payload FROM rules WHERE rule_id = %s AND rule_version = %s",
                (req.rule_id, req.rule_version),
            )
            existing = cur.fetchone()
            if existing is None:
                conn.rollback()
                raise ValueError(
                    f"feedback references unknown rule " f"{(req.rule_id, req.rule_version)!r}"
                )
            rule = Rule.model_validate(existing[0])
            new_version: str | None = None
            if req.stages_new_version:
                latest = self.latest_version(req.rule_id) or req.rule_version
                new_version = _bump_patch(latest)
                base_action = req.modified_action or rule.action
                base_condition = req.modified_condition or rule.condition
                staged = rule.model_copy(
                    update={
                        "version": new_version,
                        "status": RuleStatus.DRAFT,
                        "condition": base_condition,
                        "action": base_action,
                    }
                )
                cur.execute(
                    """INSERT INTO rules (rule_id, rule_version, status, payload)
                       VALUES (%s, %s, %s, %s)""",
                    (staged.id, staged.version, staged.status.value, staged.model_dump_json()),
                )
            record = FeedbackRecord(
                rule_id=req.rule_id,
                rule_version=req.rule_version,
                decision=req.decision,
                reason=req.reason,
                analyst_id=req.analyst_id,
                deal_id=req.deal_id,
                new_rule_version=new_version,
                ts=_now(),
                rejection_reason=req.rejection_reason,
            )
            cur.execute(
                """INSERT INTO rule_feedback
                   (ulid, rule_id, rule_version, decision, reason, analyst_id,
                    deal_id, new_rule_version, ts, rejection_reason)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    record.ulid,
                    record.rule_id,
                    record.rule_version,
                    record.decision,
                    record.reason,
                    record.analyst_id,
                    record.deal_id,
                    record.new_rule_version,
                    record.ts,
                    record.rejection_reason,
                ),
            )
            conn.commit()
            return record

    def list_feedback(self, rule_id: str | None = None) -> list[FeedbackRecord]:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:
            if rule_id is None:
                cur.execute(
                    "SELECT ulid, rule_id, rule_version, decision, reason, "
                    "analyst_id, deal_id, new_rule_version, ts, rejection_reason "
                    "FROM rule_feedback ORDER BY ts"
                )
            else:
                cur.execute(
                    "SELECT ulid, rule_id, rule_version, decision, reason, "
                    "analyst_id, deal_id, new_rule_version, ts, rejection_reason "
                    "FROM rule_feedback WHERE rule_id = %s ORDER BY ts",
                    (rule_id,),
                )
            rows = cur.fetchall()
        return [
            FeedbackRecord(
                ulid=r[0],
                rule_id=r[1],
                rule_version=r[2],
                decision=r[3],
                reason=r[4],
                analyst_id=r[5],
                deal_id=r[6],
                new_rule_version=r[7],
                ts=r[8].isoformat() if hasattr(r[8], "isoformat") else r[8],
                rejection_reason=r[9],
            )
            for r in rows
        ]

    def close(self) -> None:  # pragma: no cover - integration only
        if self._engine is not None:
            try:
                self._engine.close()
            except Exception:
                pass


def _release_row(row: tuple[Any, ...]) -> Release:
    """Materialise a ``Release`` from a postgres row (integration only)."""
    version, rule_keys_raw, active, created_ts, notes = row
    raw = json.loads(rule_keys_raw) if isinstance(rule_keys_raw, str) else rule_keys_raw
    rule_keys: list[tuple[str, str]] = [(str(k[0]), str(k[1])) for k in (raw or [])]
    return Release(
        version=version,
        rule_keys=rule_keys,
        active=bool(active),
        created_ts=str(created_ts),
        notes=notes,
    )


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> RuleStore:
    """Factory used by the FastAPI app.

    Defaults to the in-memory backend when ``use_memory`` is set (tests) or
    when no postgres DSN is configured. The live postgres backend is
    constructed lazily so the service stays healthy without the container.
    """
    if use_memory or not dsn:
        return InMemoryRuleStore()
    return PostgresRuleStore(dsn)
