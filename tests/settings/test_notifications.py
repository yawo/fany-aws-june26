"""Notifications section persistence + default seeding (AGENTS_13 §6)."""

from __future__ import annotations

from fany_settings import InMemoryPreferenceStore, Preferences

from tests.settings.conftest import headers


def test_store_seeds_defaults_on_first_get(store: InMemoryPreferenceStore, new_user) -> None:
    prefs = store.get(new_user)
    assert prefs == Preferences()
    assert prefs.notifications.email_on_complete is True
    assert prefs.notifications.flag_threshold == "high"


def test_store_update_section_returns_merged_prefs(
    store: InMemoryPreferenceStore, user_with_prefs
) -> None:
    prefs = store.update_section(
        user_with_prefs, "notifications", {"email_on_complete": False, "flag_threshold": "low"}
    )
    assert prefs.notifications.email_on_complete is False
    assert prefs.notifications.flag_threshold == "low"
    # Untouched fields keep their defaults.
    assert prefs.notifications.weekly_digest is False
    assert prefs.notifications.deal_status_change is True


def test_unknown_section_raises(store: InMemoryPreferenceStore, new_user) -> None:
    import pytest

    with pytest.raises(KeyError):
        store.update_section(new_user, "unknown_section", {"foo": "bar"})


def test_notifications_put_roundtrips_through_api(client, user_with_prefs) -> None:
    resp = client.put(
        "/settings/notifications",
        json={
            "email_on_complete": True,
            "email_on_flag": True,
            "flag_threshold": "medium",
            "weekly_digest": True,
            "deal_status_change": False,
        },
        headers=headers(user_with_prefs),
    )
    assert resp.status_code == 200
    prefs = client.get("/settings", headers=headers(user_with_prefs)).json()
    assert prefs["notifications"]["flag_threshold"] == "medium"
    assert prefs["notifications"]["deal_status_change"] is False
