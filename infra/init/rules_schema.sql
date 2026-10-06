-- AGENTS_04 rules engine schema.
-- Append-only by version: a new rule version is a new row (rule_id, rule_version
-- is the immutable PRIMARY KEY). Release rows are append-only; activating a new
-- release flips the previous release's `active` flag to FALSE without deleting
-- it, so rollback is always available. Rule `status` tracks the
-- draft/active/superseded lifecycle and is updated only on release activation
-- (mirrors audit_feedback status transitions). Feedback rows are INSERT-only.

CREATE TABLE IF NOT EXISTS rules (
    rule_id       TEXT NOT NULL,
    rule_version  TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','active','superseded')),
    payload       JSONB NOT NULL,
    created_ts    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (rule_id, rule_version)
);

CREATE INDEX IF NOT EXISTS idx_rules_status ON rules (status);
CREATE INDEX IF NOT EXISTS idx_rules_id_version ON rules (rule_id, rule_version DESC);

CREATE TABLE IF NOT EXISTS rule_releases (
    version       TEXT PRIMARY KEY,
    rule_keys     JSONB NOT NULL,
    active        BOOLEAN NOT NULL DEFAULT FALSE,
    created_ts    TIMESTAMPTZ NOT NULL DEFAULT now(),
    notes         TEXT
);

CREATE INDEX IF NOT EXISTS idx_rule_releases_active ON rule_releases (active) WHERE active;

CREATE TABLE IF NOT EXISTS rule_feedback (
    ulid              CHAR(26) PRIMARY KEY,
    rule_id           TEXT NOT NULL,
    rule_version      TEXT NOT NULL,
    decision          TEXT NOT NULL CHECK (decision IN ('confirmed','rejected','modified')),
    reason            TEXT NOT NULL,
    analyst_id        TEXT NOT NULL,
    deal_id           TEXT,
    new_rule_version  TEXT,
    ts                TIMESTAMPTZ NOT NULL DEFAULT now(),
    rejection_reason  TEXT CHECK (rejection_reason IN ('extraction_error','judgment_disagreement'))
);

CREATE INDEX IF NOT EXISTS idx_rule_feedback_rule ON rule_feedback (rule_id, rule_version);
CREATE INDEX IF NOT EXISTS idx_rule_feedback_ts ON rule_feedback (ts DESC);

-- AGENTS_25 benchmark corpus (Fable review P0 #1).
-- One row per adjustment-intensity observation, bucketed by the anonymous
-- (adjustment_type, sector, size_band) key — there is NO company/deal column,
-- so a name cannot be recorded and cannot leak (structural anonymisation).
-- ``distribution()`` reads the value list + source mix back per bucket.
CREATE TABLE IF NOT EXISTS benchmark_observations (
    id               BIGSERIAL PRIMARY KEY,
    adjustment_type  TEXT NOT NULL,
    sector           TEXT NOT NULL,
    size_band        TEXT NOT NULL,
    value            DOUBLE PRECISION NOT NULL,
    source           TEXT NOT NULL,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_benchmark_obs_bucket
    ON benchmark_observations (adjustment_type, sector, size_band);
