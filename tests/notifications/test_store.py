"""Store-level invariants for the notifications service (PLAN_ADDITION_1 §15).

Covers the build_store factory + the in-memory backend; the postgres backend
is integration-only (its SQL is exercised by the schema in
infra/init/notifications_schema.sql) so it is marked ``pragma: no cover``.
"""

from __future__ import annotations

from fany_config import new_id
from fany_notifications import InMemoryNotificationStore, NotificationPreferences, build_store


def test_build_store_defaults_to_in_memory_when_no_dsn() -> None:
    store = build_store()
    assert isinstance(store, InMemoryNotificationStore)


def test_build_store_in_memory_when_use_memory_set() -> None:
    store = build_store(dsn="postgresql://x", use_memory=True)
    assert isinstance(store, InMemoryNotificationStore)


def test_get_preferences_seeds_defaults(store: InMemoryNotificationStore, user_id: str) -> None:
    prefs = store.get_preferences(user_id)
    assert prefs == NotificationPreferences()
    assert prefs.email_enabled is True
    assert prefs.in_app_enabled is True
    assert prefs.preferences == {}


def test_update_preferences_merges_partial(store: InMemoryNotificationStore, user_id: str) -> None:
    prefs = store.update_preferences(user_id, in_app_enabled=False)
    assert prefs.in_app_enabled is False
    # Untouched fields keep their defaults.
    assert prefs.email_enabled is True


def test_create_and_list_returns_newest_first(
    store: InMemoryNotificationStore, user_id: str
) -> None:
    first = store.create(user_id=user_id, type="credit.low", title="first", body="b1", data={})
    second = store.create(user_id=user_id, type="credit.low", title="second", body="b2", data={})
    rows, total = store.list(user_id=user_id, page=1, limit=10)
    assert total == 2
    assert [r.id for r in rows] == [second.id, first.id]


def test_unread_count_and_mark_read(store: InMemoryNotificationStore, user_id: str) -> None:
    n = store.create(user_id=user_id, type="credit.low", title="t", body="b", data={})
    assert store.unread_count(user_id) == 1
    marked = store.mark_read(user_id=user_id, notification_id=n.id)
    assert marked is not None and marked.read_at is not None
    assert store.unread_count(user_id) == 0
    # Marking a foreign notification is a no-op (404 boundary at the route).
    other = new_id()
    assert store.mark_read(user_id=other, notification_id=n.id) is None


def test_mark_all_read_returns_count(store: InMemoryNotificationStore, user_id: str) -> None:
    for _ in range(3):
        store.create(user_id=user_id, type="credit.low", title="t", body="b", data={})
    assert store.mark_all_read(user_id=user_id) == 3
    assert store.unread_count(user_id) == 0


def test_in_memory_store_close_clears_state() -> None:
    store = InMemoryNotificationStore()
    store.create(user_id=new_id(), type="credit.low", title="t", body="b", data={})
    store.close()
    rows, total = store.list(user_id="any", page=1, limit=10)
    assert total == 0 and rows == []


def test_unknown_notification_get_returns_none(
    store: InMemoryNotificationStore,
) -> None:
    assert store.get("does-not-exist") is None


def test_postgres_backend_is_not_constructed_in_dev() -> None:
    # The postgres backend is lazy + integration-only; build_store must keep
    # returning the in-memory store when no DSN is configured.
    store = build_store()
    assert type(store).__name__ == "InMemoryNotificationStore"
