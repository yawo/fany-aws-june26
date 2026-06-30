"""Shared fixtures for billing-service tests (AGENTS_16).

Hermetic: in-memory billing store + mock Stripe client + a fixed webhook
secret. The billing FastAPI app runs for real so the /billing/* and
/admin/billing/* contracts are genuinely exercised, including the webhook
signature check (400 on a bad signature).
"""

from __future__ import annotations

import pytest
from fany_billing import (
    BillingSettings,
    InMemoryBillingStore,
    MockStripeClient,
    create_app,
)
from fastapi.testclient import TestClient

#: Org id shared with the AGENTS_14/15 seeds so the billing service agrees on
#: the same default org in dev (mirrors the admin/auth seed ULIDs).
SEED_ORG_ID = "01HK153X000000000000000009"
WEBHOOK_SECRET = "whsec_fany_test"


@pytest.fixture
def settings() -> BillingSettings:
    return BillingSettings(
        stripe_secret_key="sk_test_fany_dev_sentinel",
        stripe_webhook_secret=WEBHOOK_SECRET,
        portal_base_url="http://localhost:8089",
    )


@pytest.fixture
def store() -> InMemoryBillingStore:
    return InMemoryBillingStore()


@pytest.fixture
def stripe(settings: BillingSettings) -> MockStripeClient:
    return MockStripeClient(settings)


@pytest.fixture
def client(
    settings: BillingSettings,
    store: InMemoryBillingStore,
    stripe: MockStripeClient,
) -> TestClient:
    app = create_app(settings=settings, store=store, stripe=stripe)
    return TestClient(app)


def analyst_headers(org_id: str = SEED_ORG_ID) -> dict[str, str]:
    return {
        "X-User-Id": "01HK153X000000000000000010",
        "X-User-Role": "analyst",
        "X-User-Org": org_id,
    }


def admin_headers() -> dict[str, str]:
    return {
        "X-User-Id": "01HK153X000000000000000008",
        "X-User-Role": "admin",
        "X-User-Org": SEED_ORG_ID,
    }


def webhook_event(etype: str, obj: dict[str, object]) -> dict[str, object]:
    return {"type": etype, "data": {"object": obj}}


__all__ = [
    "SEED_ORG_ID",
    "WEBHOOK_SECRET",
    "admin_headers",
    "analyst_headers",
    "webhook_event",
]
