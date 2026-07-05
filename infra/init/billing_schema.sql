-- AGENTS_16 billing & MFA schema.
-- Owns the billing_accounts / billing_history tables. The license_tiers
-- table is owned by the admin service (AGENTS_14 admin_schema.sql) — the
-- billing service reads it (the seed below is a mirror so the billing
-- service is functional without a live admin service; production keeps the
-- admin service canonical).
--
-- The user_mfa + sso_configurations tables are owned by the auth service
-- (AGENTS_16 §2.2); they live in auth_schema.sql.

CREATE TABLE IF NOT EXISTS billing_accounts (
    id                       CHAR(26) PRIMARY KEY,
    organization_id          CHAR(26) NOT NULL REFERENCES organizations(id),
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

-- Durable idempotency for per-deal credit debits (FULL_REVIEW_1 A2 / AGENTS_24).
-- The deal-completion consumer debits one credit (or 0.1 for a screening pass)
-- per completed run. The run_id primary key makes the debit idempotent across
-- a consumer restart or a redelivery storm — without it, a redelivered
-- run.finished double-charges the org.
CREATE TABLE IF NOT EXISTS deal_debits (
    run_id                   VARCHAR(64) PRIMARY KEY,
    organization_id          CHAR(26) NOT NULL,
    amount                   NUMERIC(10,2) NOT NULL,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed the three license tiers so the billing service is usable immediately
-- (mirrors AGENTS_14 admin_schema.sql seeds; the admin service owns the
-- canonical matrix).
INSERT INTO license_tiers (id, name, stripe_price_id, monthly_price_cents, included_deals, overage_price_cents, features) VALUES
  ('01HK153X000000000000000005', 'starter', 'price_starter', 50000, 3, 20000,
   '{"portfolio_monitoring": false, "dcf_model": true, "lbo_model": false, "sso": false, "max_users": 1}'::jsonb),
  ('01HK153X000000000000000006', 'professional', 'price_professional', 200000, 10, 15000,
   '{"portfolio_monitoring": true, "dcf_model": true, "lbo_model": true, "sso": false, "max_users": 5}'::jsonb),
  ('01HK153X000000000000000007', 'enterprise', 'price_enterprise', 800000, 50, 10000,
   '{"portfolio_monitoring": true, "dcf_model": true, "lbo_model": true, "sso": true, "max_users": 100000}'::jsonb)
ON CONFLICT (name) DO NOTHING;

CREATE OR REPLACE FUNCTION touch_billing_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_billing_accounts_updated_at ON billing_accounts;
CREATE TRIGGER trg_billing_accounts_updated_at
    BEFORE UPDATE ON billing_accounts
    FOR EACH ROW
    EXECUTE FUNCTION touch_billing_updated_at();
