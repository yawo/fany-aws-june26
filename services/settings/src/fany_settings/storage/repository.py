"""Per-user preference store (AGENTS_13).

Two backends, mirroring the AGENTS_08 audit store pattern:
  - :class:`InMemoryPreferenceStore` — hermetic tests + dev (no live postgres).
  - :class:`PostgresPreferenceStore` — production (schema in
    ``infra/init/settings_schema.sql``); constructed lazily so the service
    boots without the container (the API falls back to in-memory in dev).

The store is keyed by ``user_id`` (a ULID). The first ``get`` for an unseen
user materialises the documented default preferences, exactly like the
``DEFAULT '{}'`` JSONB columns would on ``INSERT``.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any, Protocol, TypeVar, runtime_checkable

from fany_settings.models import (
    DEFAULTS,
    AnalysisDefaults,
    Appearance,
    ExportFormats,
    Notifications,
    Preferences,
)

log = logging.getLogger("fany_settings.storage")

#: Map a section name -> its model class. Used by the postgres backend to
#: round-trip a single JSONB column back into the typed model without each
#: route knowing the storage shape.
_SECTION_MODELS: dict[str, type[Any]] = {
    "notifications": Notifications,
    "analysis_defaults": AnalysisDefaults,
    "export_formats": ExportFormats,
    "appearance": Appearance,
}

T = TypeVar(
    "T",
    Notifications,
    AnalysisDefaults,
    ExportFormats,
    Appearance,
)


@runtime_checkable
class PreferenceStore(Protocol):
    """Per-user preference persistence (AGENTS_13)."""

    def get(self, user_id: str) -> Preferences: ...

    def get_section(self, user_id: str, section: str) -> Any: ...

    def update_section(
        self, user_id: str, section: str, payload: dict[str, Any]
    ) -> Preferences: ...

    def close(self) -> None: ...


class InMemoryPreferenceStore:
    """Process-local preference store for tests + dev.

    Thread-safe so the HTTP API + any background worker can write concurrently.
    The first ``get`` for an unseen user seeds the documented defaults; the
    :class:`Preferences` envelope is the unit of persistence so partial section
    updates always round-trip through the full model (extra fields rejected).
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._rows: dict[str, Preferences] = {}

    def get(self, user_id: str) -> Preferences:
        with self._lock:
            return self._rows.get(user_id, DEFAULTS.model_copy(deep=True))

    def get_section(self, user_id: str, section: str) -> Any:
        model = self.get(user_id)
        return getattr(model, section)

    def update_section(self, user_id: str, section: str, payload: dict[str, Any]) -> Preferences:
        model_cls = _SECTION_MODELS.get(section)
        if model_cls is None:
            raise KeyError(f"unknown preference section: {section!r}")
        with self._lock:
            current = self._rows.get(user_id, DEFAULTS.model_copy(deep=True))
            merged = {**current.model_dump()[section], **payload}
            updated_section = model_cls.model_validate(merged)
            new_prefs = current.model_copy(update={section: updated_section})
            self._rows[user_id] = new_prefs
            return new_prefs

    def close(self) -> None:
        with self._lock:
            self._rows.clear()


class PostgresPreferenceStore:
    """Production preference store backed by postgres (AGENTS_13).

    Constructed lazily from the ``SETTINGS_DATABASE_URL`` so the service boots
    without a live postgres (the API falls back to the in-memory store in dev).
    Schema lives in ``infra/init/settings_schema.sql``; writes are UPSERTs.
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

    def get(self, user_id: str) -> Preferences:  # pragma: no cover - integration only
        conn = self._connect()
        with conn.cursor() as cur:
            cur.execute(
                """SELECT notifications, analysis_defaults, export_formats, appearance
                   FROM user_preferences WHERE user_id = %s""",
                (user_id,),
            )
            row = cur.fetchone()
        if row is None:
            return DEFAULTS.model_copy(deep=True)
        return Preferences(
            notifications=Notifications.model_validate(_loads(row[0])),
            analysis_defaults=AnalysisDefaults.model_validate(_loads(row[1])),
            export_formats=ExportFormats.model_validate(_loads(row[2])),
            appearance=Appearance.model_validate(_loads(row[3])),
        )

    def get_section(self, user_id: str, section: str) -> Any:  # pragma: no cover
        return getattr(self.get(user_id), section)

    def update_section(
        self, user_id: str, section: str, payload: dict[str, Any]
    ) -> Preferences:  # pragma: no cover - integration only
        model_cls = _SECTION_MODELS.get(section)
        if model_cls is None:
            raise KeyError(f"unknown preference section: {section!r}")
        conn = self._connect()
        current = self.get(user_id)
        merged = {**current.model_dump()[section], **payload}
        updated_section = model_cls.model_validate(merged)
        new_prefs = current.model_copy(update={section: updated_section})
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO user_preferences
                   (user_id, notifications, analysis_defaults, export_formats, appearance)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (user_id) DO UPDATE SET
                     notifications = EXCLUDED.notifications,
                     analysis_defaults = EXCLUDED.analysis_defaults,
                     export_formats = EXCLUDED.export_formats,
                     appearance = EXCLUDED.appearance,
                     updated_at = NOW()""",
                (
                    user_id,
                    json.dumps(new_prefs.notifications.model_dump()),
                    json.dumps(new_prefs.analysis_defaults.model_dump()),
                    json.dumps(new_prefs.export_formats.model_dump()),
                    json.dumps(new_prefs.appearance.model_dump()),
                ),
            )
            conn.commit()
        return new_prefs

    def close(self) -> None:  # pragma: no cover - integration only
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass


def _loads(raw: Any) -> Any:
    """Normalise a JSONB cell into a dict (str -> json, already-dict passthrough)."""
    if raw is None:
        return {}
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def build_store(*, dsn: str | None = None, use_memory: bool = False) -> PreferenceStore:
    """Factory used by the FastAPI app.

    Defaults to in-memory when ``use_memory`` is set (tests) or when no postgres
    DSN is configured. The live postgres backend is constructed lazily so the
    service stays healthy without the container (mirrors AGENTS_08).
    """
    if use_memory or not dsn:
        return InMemoryPreferenceStore()
    return PostgresPreferenceStore(dsn)


__all__ = [
    "InMemoryPreferenceStore",
    "PostgresPreferenceStore",
    "PreferenceStore",
    "build_store",
]
