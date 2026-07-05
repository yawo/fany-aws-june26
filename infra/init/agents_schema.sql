-- AGENTS_05/06 agent harness run store (FULL_REVIEW_1 G1).
-- Persists the RunState envelope returned by GET /agents/runs/{id} so a
-- container restart does not lose the run list + adjusted_financials payload.
-- The LangGraph checkpointer (Redis/SQLite) already persists the router graph
-- state; this table is the HTTP-facing envelope.
--
-- Append-only by run_id (the PRIMARY KEY); a restart re-reads the run's last
-- status + adjusted_financials. ``payload`` holds the full RunState.to_dict()
-- JSON so the HTTP contract is the row (mirrors the audit_events + rules
-- stores). ``status`` is a denormalised index for the /agents/runs listing.

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id                  CHAR(26) PRIMARY KEY,
    deal_id                 TEXT NOT NULL,
    status                  TEXT NOT NULL DEFAULT 'planning'
                            CHECK (status IN (
                                'planning','dispatching','collecting','finalising',
                                'completed','partial','interrupted','failed'
                            )),
    started_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at             TIMESTAMPTZ,
    confidence              DOUBLE PRECISION,
    payload                 JSONB NOT NULL,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_deal ON agent_runs (deal_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs (status, started_at DESC);

CREATE OR REPLACE FUNCTION touch_agent_runs_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_agent_runs_updated_at ON agent_runs;
CREATE TRIGGER trg_agent_runs_updated_at
    BEFORE UPDATE ON agent_runs
    FOR EACH ROW
    EXECUTE FUNCTION touch_agent_runs_updated_at();

-- AGENTS_23 living-deal analysis versions (Fable review P0 #1).
-- Append-only per-deal snapshot log: every completed run records one version
-- (auto-incrementing per deal, parent = the prior version). Two versions diff
-- into the delta memo. ``payload`` holds the full AnalysisVersion JSON so the
-- HTTP contract is the row; (deal_id, version) is the immutable key.
CREATE TABLE IF NOT EXISTS analysis_versions (
    deal_id            TEXT NOT NULL,
    version            INTEGER NOT NULL,
    parent_version     INTEGER,
    run_id             CHAR(26) NOT NULL,
    document_set_hash  TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'completed',
    payload            JSONB NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (deal_id, version)
);

CREATE INDEX IF NOT EXISTS idx_analysis_versions_deal
    ON analysis_versions (deal_id, version DESC);
