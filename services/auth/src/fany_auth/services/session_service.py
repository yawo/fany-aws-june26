"""Session service (AGENTS_15 §3).

Sessions back refresh tokens: a refresh token carries a ``sid`` (session id)
whose hash is persisted in the ``sessions`` table. ``refresh`` rotates the
session (issue a new refresh token + new ``sid``) so a stolen refresh token
is single-use; ``logout`` revokes the session so the refresh token stops
working (AGENTS_15 success criteria: "Logout invalidates session").

Two backends, mirroring the AGENTS_08/13/14 store pattern:
  - :class:`InMemorySessionStore` — hermetic tests + dev.
  - :class:`PostgresSessionStore` — production (schema in
    ``infra/init/auth_schema.sql``); constructed lazily so the service boots
    without the container.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol, runtime_checkable

from fany_config import new_id

log = logging.getLogger("fany_auth.session")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SessionRecord:
    """One row from the ``sessions`` table."""

    id: str
    user_id: str
    refresh_token_hash: str
    user_agent: str | None
    ip_address: str | None
    expires_at: str
    created_at: str
    revoked: bool = False


@runtime_checkable
class SessionStore(Protocol):
    """Refresh-session persistence (AGENTS_15 §3)."""

    def create(
        self,
        *,
        user_id: str,
        refresh_token_hash: str,
        user_agent: str | None,
        ip_address: str | None,
        expires_at: str,
    ) -> SessionRecord: ...

    def get_by_hash(self, refresh_token_hash: str) -> SessionRecord | None: ...

    def revoke(self, refresh_token_hash: str) -> bool: ...

    def revoke_all_for_user(self, user_id: str) -> int: ...

    def close(self) -> None: ...


class InMemorySessionStore:
    """Process-local session store for tests + dev (thread-safe)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._rows: dict[str, SessionRecord] = {}
        self._by_hash: dict[str, str] = {}

    def create(
        self,
        *,
        user_id: str,
        refresh_token_hash: str,
        user_agent: str | None,
        ip_address: str | None,
        expires_at: str,
    ) -> SessionRecord:
        with self._lock:
            rec = SessionRecord(
                id=new_id(),
                user_id=user_id,
                refresh_token_hash=refresh_token_hash,
                user_agent=user_agent,
                ip_address=ip_address,
                expires_at=expires_at,
                created_at=_now(),
                revoked=False,
            )
            self._rows[rec.id] = rec
            self._by_hash[refresh_token_hash] = rec.id
            return rec

    def get_by_hash(self, refresh_token_hash: str) -> SessionRecord | None:
        with self._lock:
            sid = self._by_hash.get(refresh_token_hash)
            if sid is None:
                return None
            return self._rows.get(sid)

    def revoke(self, refresh_token_hash: str) -> bool:
        with self._lock:
            sid = self._by_hash.get(refresh_token_hash)
            if sid is None:
                return False
            rec = self._rows.get(sid)
            if rec is None or rec.revoked:
                return False
            self._rows[sid] = SessionRecord(
                id=rec.id,
                user_id=rec.user_id,
                refresh_token_hash=rec.refresh_token_hash,
                user_agent=rec.user_agent,
                ip_address=rec.ip_address,
                expires_at=rec.expires_at,
                created_at=rec.created_at,
                revoked=True,
            )
            return True

    def revoke_all_for_user(self, user_id: str) -> int:
        count = 0
        with self._lock:
            for sid, rec in list(self._rows.items()):
                if rec.user_id == user_id and not rec.revoked:
                    self._rows[sid] = SessionRecord(
                        id=rec.id,
                        user_id=rec.user_id,
                        refresh_token_hash=rec.refresh_token_hash,
                        user_agent=rec.user_agent,
                        ip_address=rec.ip_address,
                        expires_at=rec.expires_at,
                        created_at=rec.created_at,
                        revoked=True,
                    )
                    count += 1
        return count

    def close(self) -> None:
        with self._lock:
            self._rows.clear()
            self._by_hash.clear()


class PostgresSessionStore:  # pragma: no cover - integration only
    """Production session store backed by postgres (AGENTS_15 §2.2).

    Constructed lazily from ``AUTH_DATABASE_URL`` so the service boots without
    a live postgres. Schema lives in ``infra/init/auth_schema.sql``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._conn: Any = None

    def _connect(self) -> Any:
        if self._conn is not None:
            return self._conn
        import psycopg2

        self._conn = psycopg2.connect(self._dsn)
        # Reads must not hold a transaction (and its locks) open, and one
        # failed statement must not poison the connection for good.
        self._conn.autocommit = True
        return self._conn

    def create(
        self,
        *,
        user_id: str,
        refresh_token_hash: str,
        user_agent: str | None,
        ip_address: str | None,
        expires_at: str,
    ) -> SessionRecord:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO sessions (id, user_id, refresh_token_hash,
                     user_agent, ip_address, expires_at)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, user_id, refresh_token_hash,
                             user_agent, ip_address, expires_at, created_at""",
                (new_id(), user_id, refresh_token_hash, user_agent, ip_address, expires_at),
            )
            row = cur.fetchone()
        conn.commit()
        assert row is not None
        return SessionRecord(
            id=row[0],
            user_id=row[1],
            refresh_token_hash=row[2],
            user_agent=row[3],
            ip_address=row[4],
            expires_at=row[5].isoformat() if hasattr(row[6], "isoformat") else str(row[5]),
            created_at=row[6].isoformat() if hasattr(row[6], "isoformat") else str(row[6]),
            revoked=False,
        )

    def get_by_hash(self, refresh_token_hash: str) -> SessionRecord | None:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, user_id, refresh_token_hash, user_agent,
                          ip_address, expires_at, created_at
                   FROM sessions WHERE refresh_token_hash = %s""",
                (refresh_token_hash,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        return SessionRecord(
            id=row[0],
            user_id=row[1],
            refresh_token_hash=row[2],
            user_agent=row[3],
            ip_address=row[4],
            expires_at=row[5].isoformat() if hasattr(row[5], "isoformat") else str(row[5]),
            created_at=row[6].isoformat() if hasattr(row[6], "isoformat") else str(row[6]),
        )

    def revoke(self, refresh_token_hash: str) -> bool:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM sessions WHERE refresh_token_hash = %s",
                (refresh_token_hash,),
            )
            n = int(cur.rowcount)
        conn.commit()
        return n > 0

    def revoke_all_for_user(self, user_id: str) -> int:
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
            n = int(cur.rowcount)
        conn.commit()
        return n

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> SessionStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08/13/14).
    """
    if use_memory or not dsn:
        return InMemorySessionStore()
    return PostgresSessionStore(dsn)


class SessionService:
    """Create / validate / revoke refresh sessions (AGENTS_15 §3)."""

    def __init__(self, store: SessionStore, *, refresh_token_expire_days: int) -> None:
        self._store = store
        self._expire_days = refresh_token_expire_days

    @property
    def store(self) -> SessionStore:
        return self._store

    def _expires_at(self, now: datetime | None = None) -> str:
        base = now or datetime.now(UTC)
        return (base + timedelta(days=self._expire_days)).isoformat()

    def create(
        self,
        *,
        user_id: str,
        refresh_token: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> SessionRecord:
        return self._store.create(
            user_id=user_id,
            refresh_token_hash=_hash_token(refresh_token),
            user_agent=user_agent,
            ip_address=ip_address,
            expires_at=self._expires_at(),
        )

    def validate(self, refresh_token: str) -> SessionRecord | None:
        """Return the live session for a refresh token, or ``None`` if revoked/missing/expired."""
        rec = self._store.get_by_hash(_hash_token(refresh_token))
        if rec is None or rec.revoked:
            return None
        if datetime.fromisoformat(rec.expires_at) < datetime.now(UTC):
            return None
        return rec

    def revoke(self, refresh_token: str) -> bool:
        return self._store.revoke(_hash_token(refresh_token))

    def revoke_all_for_user(self, user_id: str) -> int:
        return self._store.revoke_all_for_user(user_id)


__all__ = [
    "InMemorySessionStore",
    "PostgresSessionStore",
    "SessionRecord",
    "SessionService",
    "SessionStore",
    "build_store",
]
