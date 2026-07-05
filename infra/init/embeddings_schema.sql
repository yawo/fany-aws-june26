-- pgvector embeddings store for the cross-document linker (FULL_REVIEW_1 C1).
-- The PRD Layer 2 mandate is "pgvectorscale handles retrieval"; the previous
-- implementation retrieved from a per-run in-memory dict (O(deal_docs^2) and
-- unretrievable across deals). This table is the shared vector store the
-- adjustment-dataset moat (PRD Moat 1) accumulates into.
--
-- The vectorscale disk-ANN index (diskann) is created when the extension is
-- present; pgvector's ivfflat is the fallback. Both are additive (CREATE INDEX
-- IF NOT EXISTS) so a partial extension install does not block boot.

CREATE TABLE IF NOT EXISTS embeddings (
    ulid            CHAR(26) PRIMARY KEY,
    deal_id         TEXT NOT NULL,
    node_ulid       TEXT NOT NULL,
    embedding        vector(384) NOT NULL,
    model_version   TEXT NOT NULL,
    ts              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_embeddings_deal ON embeddings (deal_id, ts DESC);
CREATE INDEX IF NOT EXISTS idx_embeddings_node ON embeddings (node_ulid);

-- pgvector cosine similarity index. vectorscale's diskann is preferred when
-- available; fall back to ivfflat (pgvector) for lists-based ANN.
DO $$
BEGIN
    -- vectorscale disk-ANN (preferred; ships in timescale/timescaledb-ha).
    EXECUTE 'CREATE INDEX IF NOT EXISTS idx_embeddings_diskann ON embeddings '
            'USING diskann (embedding vector_cosine_ops)';
EXCEPTION
    WHEN OTHERS THEN
        -- pgvector ivfflat fallback (cosine ops).
        BEGIN
            EXECUTE 'CREATE INDEX IF NOT EXISTS idx_embeddings_ivfflat ON embeddings '
                    'USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)';
        EXCEPTION
            WHEN OTHERS THEN
                RAISE NOTICE 'pgvector index creation skipped: %', SQLERRM;
        END;
    END $$;

-- AGENTS_21 deal Q&A history (Fable review P0 #1).
-- The audit-visible transcript per deal: one row per Q&A exchange, ``payload``
-- holds the full QAAnswer JSON. GET /deals/{id}/qa/history reads it back so a
-- restart does not wipe the deal's conversation. (The per-exchange audit
-- envelope is separately durable via the audit service's deal.qa sink.)
CREATE TABLE IF NOT EXISTS qa_history (
    id          BIGSERIAL PRIMARY KEY,
    deal_id     TEXT NOT NULL,
    payload     JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_qa_history_deal ON qa_history (deal_id, id);
