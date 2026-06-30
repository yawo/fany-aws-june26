"""Store-level invariants for the settings service (AGENTS_13).

Covers the build_store factory + the in-memory backend; the postgres backend
is integration-only (its SQL is exercised by the schema in
infra/init/settings_schema.sql) so it is marked ``pragma: no cover``.
"""

from __future__ import annotations

from fany_settings import InMemoryPreferenceStore, Preferences, build_store


def test_build_store_defaults_to_in_memory_when_no_dsn() -> None:
    store = build_store()
    assert isinstance(store, InMemoryPreferenceStore)


def test_build_store_in_memory_when_use_memory_set() -> None:
    store = build_store(dsn="postgresql://x", use_memory=True)
    assert isinstance(store, InMemoryPreferenceStore)


def test_in_memory_store_close_clears_state() -> None:
    store = InMemoryPreferenceStore()
    store.update_section("u1", "appearance", {"theme": "dark"})
    store.close()
    # After close, state is reset; a new get seeds defaults again.
    prefs = store.get("u1")
    assert prefs == Preferences()


def test_get_section_returns_typed_model() -> None:
    store = InMemoryPreferenceStore()
    notif = store.get_section("u1", "notifications")
    assert notif.email_on_complete is True
    assert notif.flag_threshold == "high"
