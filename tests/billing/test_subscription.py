"""Subscription + admin accounts + crypto (AGENTS_16 §2.4 + §2.5 + §5)."""

from __future__ import annotations

from fany_billing import InMemoryBillingStore, decrypt, encrypt
from fany_billing.models import BillingAccountCreate, BillingAccountUpdate


def test_in_memory_store_seeds_three_tiers() -> None:
    store = InMemoryBillingStore()
    tiers = store.list_tiers()
    assert {t.name for t in tiers} == {"starter", "professional", "enterprise"}
    prof = store.get_tier("professional")
    assert prof is not None
    assert prof.included_deals == 10
    assert prof.stripe_price_id == "price_professional"


def test_get_tier_by_stripe_price() -> None:
    store = InMemoryBillingStore()
    assert store.get_tier_by_stripe_price("price_enterprise").name == "enterprise"
    assert store.get_tier_by_stripe_price("price_unknown") is None


def test_create_and_update_account() -> None:
    from fany_config import new_id

    store = InMemoryBillingStore()
    org_id = new_id()
    account = store.create_account(
        BillingAccountCreate(
            organization_id=org_id,
            stripe_customer_id="cus_1",
            billing_email="billing@example.com",
        )
    )
    assert account.tier == "starter"
    assert account.status == "incomplete"

    updated = store.update_account(
        account.id,
        BillingAccountUpdate(tier="professional", status="active"),
    )
    assert updated.tier == "professional"
    assert updated.status == "active"

    # The credits mirror reflects the new tier's included_deals.
    used, included = store.get_credits(org_id)
    assert used == 0
    assert included == 10


def test_duplicate_account_for_org_rejected() -> None:
    from fany_config import new_id

    store = InMemoryBillingStore()
    org_id = new_id()
    store.create_account(BillingAccountCreate(organization_id=org_id, stripe_customer_id="cus_1"))
    import pytest

    with pytest.raises(ValueError):
        store.create_account(
            BillingAccountCreate(organization_id=org_id, stripe_customer_id="cus_2")
        )


def test_crypto_roundtrip() -> None:
    plaintext = "super-secret-totp-secret"
    envelope = encrypt(plaintext, key="a-32-byte-or-longer-passphrase-xx")
    assert envelope.startswith("v1.")
    assert decrypt(envelope, key="a-32-byte-or-longer-passphrase-xx") == plaintext


def test_crypto_wrong_key_fails() -> None:
    import pytest

    envelope = encrypt("secret", key="correct-key-32-bytes-xxxxxxxxxxxx")
    with pytest.raises(ValueError):
        decrypt(envelope, key="wrong-key-32-bytes-xxxxxxxxxxxxxxxx")


def test_crypto_tampered_envelope_fails() -> None:
    import pytest

    envelope = encrypt("secret", key="correct-key-32-bytes-xxxxxxxxxxxx")
    tampered = envelope[:-4] + "AAAA"
    with pytest.raises(ValueError):
        decrypt(tampered, key="correct-key-32-bytes-xxxxxxxxxxxx")


def test_admin_accounts_filter_by_tier(client) -> None:
    import json

    from fany_config import new_id

    from tests.billing.conftest import WEBHOOK_SECRET, webhook_event

    # Two orgs on different tiers.
    for org, tier in [(new_id(), "starter"), (new_id(), "enterprise")]:
        completed = webhook_event(
            "checkout.session.completed",
            {
                "id": f"cs_{tier}",
                "metadata": {"org_id": org, "tier": tier},
                "subscription": f"sub_{tier}",
            },
        )
        client.post(
            "/billing/webhooks/stripe",
            content=json.dumps(completed).encode(),
            headers={"stripe-signature": WEBHOOK_SECRET},
        )

    admin_headers = {
        "X-User-Id": "01HK153X000000000000000008",
        "X-User-Role": "admin",
    }
    resp = client.get(
        "/admin/billing/accounts",
        params={"tier": "enterprise"},
        headers=admin_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["accounts"][0]["tier"] == "enterprise"
