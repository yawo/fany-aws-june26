-- Portfolio monitoring schema (FULL_REVIEW_1 A1).
-- The PRD's year-2 recurring revenue line ("Portfolio monitoring at EUR 800
-- per company per month") + Moat 3 ("workflow lock-in: portfolio monitoring
-- uses Fany-normalised financials as the baseline") depend on a data model
-- that did not exist (only a seeded feature flag with nothing behind it).
--
-- This scaffold adds the three tables the year-2 migration needs:
--   portfolio_company   — a company in a fund's portfolio (1:many deals).
--   covenant            — a covenant (leverage, interest cover, ...) tracked
--                          against a portfolio company's recurring snapshots.
--   recurring_snapshot  — a Fany-normalised baseline at a point in time.
--
-- The POST /portfolio/{company_id}/snapshot endpoint on the dashboard service
-- records a baseline; it returns 503 Not Implemented until the snapshot writer
-- lands (the schema is the migration-ready foundation, not the writer).

CREATE TABLE IF NOT EXISTS portfolio_company (
    id              CHAR(26) PRIMARY KEY,
    fund_id         CHAR(26) NOT NULL,
    name            VARCHAR(255) NOT NULL,
    sector          TEXT,
    currency        VARCHAR(8) NOT NULL DEFAULT 'EUR',
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','divested','watchlist')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_portfolio_company_fund ON portfolio_company (fund_id, status);

CREATE TABLE IF NOT EXISTS recurring_snapshot (
    id              CHAR(26) PRIMARY KEY,
    portfolio_company_id CHAR(26) NOT NULL REFERENCES portfolio_company(id) ON DELETE CASCADE,
    deal_id         CHAR(26),
    period          TEXT NOT NULL,  -- e.g. '2026-Q2', '2026-06'
    revenue         DOUBLE PRECISION,
    ebitda          DOUBLE PRECISION,
    net_debt        DOUBLE PRECISION,
    adjusted_financials JSONB NOT NULL,  -- the Fany-normalised baseline payload
    confidence      DOUBLE PRECISION,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_recurring_snapshot_company_period
    ON recurring_snapshot (portfolio_company_id, period DESC);
CREATE INDEX IF NOT EXISTS idx_recurring_snapshot_deal ON recurring_snapshot (deal_id);

CREATE TABLE IF NOT EXISTS covenant (
    id              CHAR(26) PRIMARY KEY,
    portfolio_company_id CHAR(26) NOT NULL REFERENCES portfolio_company(id) ON DELETE CASCADE,
    name            VARCHAR(255) NOT NULL,  -- e.g. 'Total leverage', 'Interest cover'
    metric          TEXT NOT NULL,          -- the computed metric key
    threshold       DOUBLE PRECISION,       -- the covenant limit
    direction       TEXT NOT NULL CHECK (direction IN ('le', 'ge')),
    period          TEXT,                   -- the period the covenant applies to
    status          TEXT NOT NULL DEFAULT 'compliant'
                    CHECK (status IN ('compliant','breach','warning','pending')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_covenant_company_status ON covenant (portfolio_company_id, status);

CREATE OR REPLACE FUNCTION touch_portfolio_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_portfolio_company_updated_at ON portfolio_company;
CREATE TRIGGER trg_portfolio_company_updated_at
    BEFORE UPDATE ON portfolio_company
    FOR EACH ROW
    EXECUTE FUNCTION touch_portfolio_updated_at();

DROP TRIGGER IF EXISTS trg_covenant_updated_at ON covenant;
CREATE TRIGGER trg_covenant_updated_at
    BEFORE UPDATE ON covenant
    FOR EACH ROW
    EXECUTE FUNCTION touch_portfolio_updated_at();
