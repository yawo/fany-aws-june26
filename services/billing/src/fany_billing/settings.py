"""Billing service settings (AGENTS_16 §3).

Env-driven; deliberately does not import ``fany_config.Settings`` (which
requires DB/MinIO creds the billing service does not own) so the billing
service stays focused on Stripe + subscription state. The shared ``ULID`` +
``new_id`` helpers come from ``fany_config`` so ids stay canonical across the
platform.

Stripe is hermetic by default: when ``STRIPE_SECRET_KEY`` is unset (or set to
the dev sentinel) the :class:`MockStripeClient` is used so the service + its
tests boot without a live Stripe account — mirroring the hermetic posture of
AGENTS_08/13/14/15.
"""

from __future__ import annotations

import os

#: Sentinel value that selects the in-process mock Stripe client. Lets the
#: service + tests exercise the full Stripe webhook/checkout contract without
#: a live Stripe account (mirrors AGENTS_08 Presidio mock, AGENTS_15 dev JWT).
STRIPE_MOCK_KEY = "sk_test_fany_dev_sentinel"

#: Default encryption key for the AES-256-GCM envelope that protects billing
#: secrets at rest (none stored in this service today; reserved for SSO/MFA
#: config when AGENTS_16 moves SSO config into the billing-adjacent store).
DEFAULT_BILLING_ENCRYPTION_KEY = "fany-billing-dev-key-32-bytes-xxxxxxxx"


class BillingSettings:
    """Env-driven billing service settings.

    Each field reads the environment at construction time; the constructor
    accepts overrides so tests can pin a value without touching ``os.environ``
    (e.g. point at a known webhook secret + mock Stripe).
    """

    def __init__(
        self,
        *,
        stripe_secret_key: str | None = None,
        stripe_publishable_key: str | None = None,
        stripe_webhook_secret: str | None = None,
        billing_encryption_key: str | None = None,
        database_url: str | None = None,
        portal_base_url: str | None = None,
        notifications_base_url: str | None = None,
    ) -> None:
        self.stripe_secret_key = (
            stripe_secret_key
            if stripe_secret_key is not None
            else (os.environ.get("STRIPE_SECRET_KEY", STRIPE_MOCK_KEY))
        )
        self.stripe_publishable_key = (
            stripe_publishable_key
            if stripe_publishable_key is not None
            else os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
        )
        self.stripe_webhook_secret = (
            stripe_webhook_secret
            if stripe_webhook_secret is not None
            else os.environ.get("STRIPE_WEBHOOK_SECRET", "whsec_fany_dev")
        )
        self.billing_encryption_key = (
            billing_encryption_key
            if billing_encryption_key is not None
            else os.environ.get("BILLING_ENCRYPTION_KEY", DEFAULT_BILLING_ENCRYPTION_KEY)
        )
        self.database_url = (
            database_url
            if database_url is not None
            else (os.environ.get("BILLING_DATABASE_URL", ""))
        )
        self.portal_base_url = (
            portal_base_url
            if portal_base_url is not None
            else os.environ.get("PORTAL_BASE_URL", "http://localhost:8089")
        )
        self.notifications_base_url = (
            notifications_base_url
            if notifications_base_url is not None
            else os.environ.get("NOTIFICATIONS_BASE_URL", "")
        )

    def validate_production(self) -> None:
        """Refuse to boot with default secrets in production."""
        env = os.environ.get("FANY_ENV", "production")
        if env == "dev":
            return
        if self.stripe_secret_key == STRIPE_MOCK_KEY:
            raise RuntimeError("STRIPE_SECRET_KEY must be set in production")
        if self.billing_encryption_key == DEFAULT_BILLING_ENCRYPTION_KEY:
            raise RuntimeError("BILLING_ENCRYPTION_KEY must be set in production")

    @property
    def use_mock_stripe(self) -> bool:
        return not self.stripe_secret_key or self.stripe_secret_key == STRIPE_MOCK_KEY


__all__ = ["STRIPE_MOCK_KEY", "BillingSettings", "DEFAULT_BILLING_ENCRYPTION_KEY"]
