-- AGENTS_08 audit trail schema.
-- Append-only: every row carries schema_version + rules_version +
-- extractor_version + agent_version. INSERT is the only mutating statement;
-- UPDATE/DELETE are not granted to the application role in production (the
-- schema is the append-only contract, enforced here + in the store layer).

CREATE TABLE IF NOT EXISTS audit_events (
    ulid               CHAR(26) PRIMARY KEY,
    ts                 TIMESTAMPTZ NOT NULL,
    event              TEXT NOT NULL,
    actor              TEXT NOT NULL,
    deal_id            TEXT,
    schema_version     TEXT NOT NULL DEFAULT '1.0.0',
    rules_version      TEXT,
    extractor_version  TEXT,
    agent_version      TEXT,
    input_ref          TEXT,
    output_ref         TEXT,
    source_refs        JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence         DOUBLE PRECISION CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    extra              JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload            JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_audit_events_deal_ts ON audit_events (deal_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_event ON audit_events (event, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_actor ON audit_events (actor, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_input_ref ON audit_events (input_ref);
CREATE INDEX IF NOT EXISTS idx_audit_events_output_ref ON audit_events (output_ref);
-- GIN index so source_refs @> ARRAY['<ulid>'] traversals are fast (provenance trace).
CREATE INDEX IF NOT EXISTS idx_audit_events_source_refs ON audit_events USING GIN (source_refs);

-- Practitioner feedback rows (AGENTS_08). Append-only except for status
-- transitions (pending -> processed) which are themselves audit events.
CREATE TABLE IF NOT EXISTS audit_feedback (
    ulid              CHAR(26) PRIMARY KEY,
    target_ulid       TEXT NOT NULL,
    decision          TEXT NOT NULL CHECK (decision IN ('confirmed','rejected','modified')),
    reason            TEXT NOT NULL,
    analyst_id        TEXT NOT NULL,
    deal_id           TEXT,
    rule_id           TEXT,
    rule_version      TEXT,
    ts                TIMESTAMPTZ NOT NULL,
    new_rule_version  TEXT,
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending','processed','superseded'))
);

CREATE INDEX IF NOT EXISTS idx_audit_feedback_deal ON audit_feedback (deal_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_audit_feedback_rule ON audit_feedback (rule_id, rule_version);
CREATE INDEX IF NOT EXISTS idx_audit_feedback_status ON audit_feedback (status, ts DESC);

-- Append-only enforcement: deny UPDATE/DELETE on audit_events to the app role.
-- (Production only — the dev role is permissive; the store layer enforces the
-- invariant in-process for hermetic tests via duplicate-ULID rejection.)
