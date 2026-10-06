"""Every production Postgres store round-trips against a real database.

These stores had no test at all; the ones that did turned up JSONB read as a
string, TIMESTAMPTZ read as a string, a status column the reads ignored and
swapped query parameters. Run against a throwaway database, never the dev one:

    POSTGRES_DSN=postgresql://...:55433/fany REQUIRES_INFRA=1 pytest tests/infra/test_postgres_stores_live.py
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import pytest
from fany_config import get_settings, new_id

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("REQUIRES_INFRA") != "1", reason="needs live postgres"),
]


def _dsn() -> str:
    return get_settings().postgres_dsn


def _soon() -> str:
    return (datetime.now(UTC) + timedelta(days=1)).isoformat()


def _org() -> str:
    import psycopg2

    org = str(new_id())
    with psycopg2.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO organizations (id, name) VALUES (%s, 'Live test')", (org,))
    return org


def _user() -> str:
    from fany_auth.models.user import UserCreate
    from fany_auth.storage.repository import PostgresAuthStore

    email = f"{new_id()}@example.com".lower()
    return (
        PostgresAuthStore(dsn=_dsn())
        .create_user(UserCreate(email=email, password="Correct-horse-9"))
        .id
    )


def test_portfolio_store() -> None:
    from fany_dashboard.portfolio import PortfolioCompany, PostgresPortfolioStore

    from tests.dashboard.test_portfolio import _af

    store = PostgresPortfolioStore(dsn=_dsn())
    fund, company = str(new_id()), str(new_id())
    store.add_company(PortfolioCompany(id=company, fund_id=fund, name="Acme"))
    assert [c.id for c in store.list_companies(fund)] == [company]
    store.record_snapshot(
        fund,
        company,
        period="2026-Q1",
        adjusted_financials=_af("run-1", 10.0, one_off=False),
        deal_id="run-1",
    )
    assert [s.period for s in store.list_snapshots(fund, company)] == ["2026-Q1"]
    assert store.get_company(fund, company).name == "Acme"
    store.ebitda_sparkline(company)
    store.is_billable(company)


def test_billing_store() -> None:
    from fany_billing.models import BillingAccountCreate
    from fany_billing.storage.repository import PostgresBillingStore

    store = PostgresBillingStore(dsn=_dsn())
    org = _org()
    store.create_account(BillingAccountCreate(organization_id=org, stripe_customer_id=f"cus_{org}"))
    assert store.get_account_by_org(org) is not None
    store.add_credits(org, 5)
    store.get_credits(org)
    run = str(new_id())
    assert store.mark_deal_debited(run) is True
    assert store.mark_deal_debited(run) is False  # a run is billed once
    assert store.list_tiers()
    store.list_accounts()


def test_preference_store() -> None:
    from fany_settings.storage.repository import PostgresPreferenceStore

    store = PostgresPreferenceStore(dsn=_dsn())
    user = str(new_id())
    store.get(user)
    prefs = store.update_section(user, "appearance", {"theme": "dark"})
    assert store.get(user) == prefs


def test_session_store() -> None:
    from fany_auth.services.session_service import PostgresSessionStore

    store = PostgresSessionStore(dsn=_dsn())
    user, token = _user(), f"hash-{new_id()}"
    store.create(
        user_id=user,
        refresh_token_hash=token,
        user_agent="t",
        ip_address="127.0.0.1",
        expires_at=_soon(),
    )
    assert store.get_by_hash(token) is not None
    assert store.revoke(token) is True


def test_notification_store() -> None:
    from fany_notifications.storage.repository import PostgresNotificationStore

    store = PostgresNotificationStore(dsn=_dsn())
    user = _user()
    note = store.create(user_id=user, type="credit.low", title="Low", body="b", data={"left": 1})
    assert store.get(note.id) is not None
    items, total = store.list(user_id=user, page=1, limit=10)
    assert total == 1 and items[0].data == {"left": 1}
    assert store.unread_count(user) == 1
    store.mark_read(user_id=user, notification_id=note.id)
    assert store.unread_count(user) == 0
    store.update_preferences(user, email_enabled=False)
    assert store.get_preferences(user).email_enabled is False


def test_auth_store() -> None:
    from fany_auth.models.user import UserCreate
    from fany_auth.storage.repository import PostgresAuthStore

    store = PostgresAuthStore(dsn=_dsn())
    email = f"{new_id()}@example.com".lower()
    user = store.create_user(UserCreate(email=email, name="A", password="Correct-horse-9"))
    assert store.get_user_by_email(email).id == user.id
    token = f"reset-{new_id()}"
    store.create_password_reset(user_id=user.id, token_hash=token, expires_at=_soon())
    assert store.consume_password_reset(token) == user.id
    assert store.consume_password_reset(token) is None  # single use
