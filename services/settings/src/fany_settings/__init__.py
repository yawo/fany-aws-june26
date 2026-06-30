"""fany-settings: user preferences & settings service (AGENTS_13).

Stores per-user notification, analysis-default, export-format, and appearance
preferences. The portal BFF resolves the authenticated principal and forwards
the user id to the settings service as ``X-User-Id``; the service is never
exposed to the browser.

Public surface:
    create_app                 — FastAPI app (GET /settings, PUT /settings/<section>).
    PreferenceStore            — per-user preference persistence protocol.
    InMemoryPreferenceStore    — hermetic tests + dev backend.
    PostgresPreferenceStore    — production backend (lazy; schema in
                                  infra/init/settings_schema.sql).
    Preferences / Notifications / AnalysisDefaults / ExportFormats /
        Appearance — Pydantic preference sections (defaults + 422 validation).
"""

from __future__ import annotations

from fany_settings.api import create_app
from fany_settings.models import (
    AnalysisDefaults,
    Appearance,
    ExportFormats,
    Notifications,
    Preferences,
    Section,
)
from fany_settings.storage import (
    InMemoryPreferenceStore,
    PostgresPreferenceStore,
    PreferenceStore,
    build_store,
)

__all__ = [
    "AnalysisDefaults",
    "Appearance",
    "ExportFormats",
    "InMemoryPreferenceStore",
    "Notifications",
    "PostgresPreferenceStore",
    "PreferenceStore",
    "Preferences",
    "Section",
    "build_store",
    "create_app",
]
