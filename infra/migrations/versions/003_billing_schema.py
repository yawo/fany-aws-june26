"""Create billing schema (billing_accounts, billing_history).

Revision ID: 003
Revises: 002
Create Date: 2024-01-01 00:00:02.000000

Reference: infra/init/billing_schema.sql
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS billing_accounts (
        id                       CHAR(26) PRIMARY KEY,
        organization_id          CHAR(26) NOT NULL,
        stripe_customer_id       VARCHAR(255) UNIQUE NOT NULL,
        stripe_subscription_id   VARCHAR(255),
        tier                     VARCHAR(50) NOT NULL DEFAULT 'starter'
                                 CHECK (tier IN ('starter','professional','enterprise')),
        status                   VARCHAR(50) NOT NULL DEFAULT 'incomplete'
                                 CHECK (status IN ('active','past_due','canceled','trialing','incomplete')),
        billing_email            VARCHAR(255),
        billing_address          JSONB,
        payment_method_last4     VARCHAR(4),
        payment_method_brand     VARCHAR(50),
        current_period_start    TIMESTAMPTZ,
        current_period_end      TIMESTAMPTZ,
        cancel_at_period_end     BOOLEAN NOT NULL DEFAULT false,
        created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_billing_accounts_org ON billing_accounts (organization_id);
    CREATE INDEX IF NOT EXISTS idx_billing_accounts_customer ON billing_accounts (stripe_customer_id);
    CREATE INDEX IF NOT EXISTS idx_billing_accounts_tier ON billing_accounts (tier);

    CREATE TABLE IF NOT EXISTS billing_history (
        id                       CHAR(26) PRIMARY KEY,
        billing_account_id       CHAR(26) NOT NULL REFERENCES billing_accounts(id) ON DELETE CASCADE,
        stripe_invoice_id        VARCHAR(255) UNIQUE NOT NULL,
        amount_cents             INTEGER NOT NULL,
        currency                 VARCHAR(3) NOT NULL DEFAULT 'EUR',
        status                   VARCHAR(50) NOT NULL,
        invoice_pdf_url          VARCHAR(500),
        invoice_date             TIMESTAMPTZ NOT NULL,
        created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE INDEX IF NOT EXISTS idx_billing_history_account ON billing_history (billing_account_id);
    CREATE INDEX IF NOT EXISTS idx_billing_history_date ON billing_history (invoice_date);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS billing_history CASCADE;")
    op.execute("DROP TABLE IF EXISTS billing_accounts CASCADE;")
