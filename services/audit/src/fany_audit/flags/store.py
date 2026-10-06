"""Flag lifecycle store (AGENTS_22).

Holds the mutable lifecycle overlay (:class:`FlagState`) keyed by ``flag_id``.
Flags default to ``open`` on first touch; the store folds status changes and
supports the partner's Monday-morning query (``?status=open&assignee=me``).

Hermetic default is in-memory; the Postgres backing is the documented upgrade
path — the interface below is what the API depends on.

# ponytail: in-memory dict; swap for a Postgres table when lifecycle state
# must survive a restart (same pattern as the audit store).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol

from fany_config import FlagState, FlagStatus


def _now() -> str:
    return datetime.now(UTC).isoformat()


class FlagLifecycleStore(Protocol):
    """Read/write contract the API depends on."""

    def get(self, deal_id: str, flag_id: str) -> FlagState: ...

    def set_status(
        self,
        deal_id: str,
        flag_id: str,
        *,
        status: FlagStatus,
        assignee: str | None = None,
        resolution_note: str | None = None,
    ) -> FlagState: ...

    def list(
        self,
        deal_id: str,
        *,
        status: FlagStatus | None = None,
        assignee: str | None = None,
    ) -> list[FlagState]: ...


class InMemoryFlagLifecycleStore:
    """Hermetic in-memory implementation of :class:`FlagLifecycleStore`."""

    def __init__(self) -> None:
        self._states: dict[tuple[str, str], FlagState] = {}

    def get(self, deal_id: str, flag_id: str) -> FlagState:
        state = self._states.get((deal_id, flag_id))
        if state is None:
            state = FlagState(flag_id=flag_id, deal_id=deal_id, updated_at=_now())
            self._states[(deal_id, flag_id)] = state
        return state

    def set_status(
        self,
        deal_id: str,
        flag_id: str,
        *,
        status: FlagStatus,
        assignee: str | None = None,
        resolution_note: str | None = None,
    ) -> FlagState:
        current = self.get(deal_id, flag_id)
        state = FlagState(
            flag_id=flag_id,
            deal_id=deal_id,
            status=status,
            # Sticky fields: keep the prior value unless the caller overrides it.
            assignee=assignee if assignee is not None else current.assignee,
            resolution_note=(
                resolution_note if resolution_note is not None else current.resolution_note
            ),
            resolved_at=_now() if status.is_resolved else None,
            updated_at=_now(),
        )
        self._states[(deal_id, flag_id)] = state
        return state

    def list(
        self,
        deal_id: str,
        *,
        status: FlagStatus | None = None,
        assignee: str | None = None,
    ) -> list[FlagState]:
        out = [s for s in self._states.values() if s.deal_id == deal_id]
        if status is not None:
            out = [s for s in out if s.status == status]
        if assignee is not None:
            out = [s for s in out if s.assignee == assignee]
        return sorted(out, key=lambda s: s.flag_id)


class PostgresFlagLifecycleStore(InMemoryFlagLifecycleStore):
    """Production flag lifecycle store backed by postgres (Fable review P0 #1).

    Mirrors :class:`fany_agents.versions.PostgresVersionStore`: the in-memory
    contract is unchanged, but every ``set_status`` upserts the row into the
    ``flag_lifecycle`` table (schema in ``infra/init/audit_schema.sql``) so flag
    assignments + resolution notes survive a restart. Reads go to the table so a
    sibling replica / restart sees the same state. Constructed lazily from the
    DSN so the service boots without a live postgres.
    """

    def __init__(self, dsn: str) -> None:  # pragma: no cover - integration only
        super().__init__()
        self._dsn = dsn
        self._conn: object | None = None

    def _connect(self) -> object:  # pragma: no cover - integration only
        if self._conn is not None:
            return self._conn
        import psycopg2

        conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        conn.autocommit = True
        self._conn = conn
        return self._conn

    def _row_to_state(self, row: tuple[object, ...]) -> FlagState:  # pragma: no cover
        return FlagState(
            deal_id=str(row[0]),
            flag_id=str(row[1]),
            status=FlagStatus(str(row[2])),
            assignee=str(row[3]) if row[3] is not None else None,
            resolution_note=str(row[4]) if row[4] is not None else None,
            resolved_at=str(row[5]) if row[5] else None,
            updated_at=str(row[6]),
        )

    def get(self, deal_id: str, flag_id: str) -> FlagState:  # pragma: no cover
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT deal_id, flag_id, status, assignee, resolution_note, "
                "resolved_at, updated_at FROM flag_lifecycle "
                "WHERE deal_id = %s AND flag_id = %s",
                (deal_id, flag_id),
            )
            row = cur.fetchone()
        if row is None:
            return FlagState(flag_id=flag_id, deal_id=deal_id, updated_at=_now())
        return self._row_to_state(row)

    def set_status(
        self,
        deal_id: str,
        flag_id: str,
        *,
        status: FlagStatus,
        assignee: str | None = None,
        resolution_note: str | None = None,
    ) -> FlagState:  # pragma: no cover - integration only
        current = self.get(deal_id, flag_id)
        state = FlagState(
            flag_id=flag_id,
            deal_id=deal_id,
            status=status,
            assignee=assignee if assignee is not None else current.assignee,
            resolution_note=(
                resolution_note if resolution_note is not None else current.resolution_note
            ),
            resolved_at=_now() if status.is_resolved else None,
            updated_at=_now(),
        )
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                """INSERT INTO flag_lifecycle
                       (deal_id, flag_id, status, assignee, resolution_note,
                        resolved_at, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (deal_id, flag_id) DO UPDATE SET
                       status = EXCLUDED.status,
                       assignee = EXCLUDED.assignee,
                       resolution_note = EXCLUDED.resolution_note,
                       resolved_at = EXCLUDED.resolved_at,
                       updated_at = EXCLUDED.updated_at""",
                (
                    deal_id,
                    flag_id,
                    str(state.status.value),
                    state.assignee,
                    state.resolution_note,
                    state.resolved_at,
                    state.updated_at,
                ),
            )
            conn.commit()  # type: ignore[attr-defined]
        return state

    def list(
        self,
        deal_id: str,
        *,
        status: FlagStatus | None = None,
        assignee: str | None = None,
    ) -> list[FlagState]:  # pragma: no cover - integration only
        clauses = ["deal_id = %s"]
        params: list[object] = [deal_id]
        if status is not None:
            clauses.append("status = %s")
            params.append(str(status.value))
        if assignee is not None:
            clauses.append("assignee = %s")
            params.append(assignee)
        conn = self._connect()
        with conn.cursor() as cur:  # type: ignore[attr-defined]
            cur.execute(
                "SELECT deal_id, flag_id, status, assignee, resolution_note, "
                "resolved_at, updated_at FROM flag_lifecycle "
                f"WHERE {' AND '.join(clauses)} ORDER BY flag_id",
                tuple(params),
            )
            rows = cur.fetchall()
        return [self._row_to_state(r) for r in rows]


def get_flag_store(dsn: str | None = None) -> FlagLifecycleStore:
    """Return a flag store: postgres when a DSN is set, else in-memory."""
    if dsn:
        return PostgresFlagLifecycleStore(dsn)
    return InMemoryFlagLifecycleStore()


__all__ = [
    "FlagLifecycleStore",
    "InMemoryFlagLifecycleStore",
    "PostgresFlagLifecycleStore",
    "get_flag_store",
]
