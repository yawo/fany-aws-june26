-- AGENTS_26 IC-grade distribution: share links + access log (Fable review P0 #1).
-- The output service is otherwise stateless (it renders PDFs into MinIO), but
-- share links are a CONFIDENTIALITY record: a revocation that silently resets on
-- restart, or a token minted by a sibling replica that another replica cannot
-- resolve, is the exact trust-killer class §2 of the plan exists to prevent.
-- These two tables make revocation + the access log durable and replica-shared.

CREATE TABLE IF NOT EXISTS share_links (
    id               CHAR(26) PRIMARY KEY,
    token            TEXT NOT NULL UNIQUE,
    deal_id          TEXT NOT NULL,
    artifact         TEXT NOT NULL,
    recipient_email  TEXT NOT NULL,
    watermark        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at       TIMESTAMPTZ NOT NULL,
    revoked          BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS idx_share_links_deal ON share_links (deal_id);
CREATE INDEX IF NOT EXISTS idx_share_links_token ON share_links (token);

CREATE TABLE IF NOT EXISTS share_accesses (
    id           BIGSERIAL PRIMARY KEY,
    share_id     CHAR(26) NOT NULL REFERENCES share_links (id) ON DELETE CASCADE,
    accessed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    ip           TEXT
);

CREATE INDEX IF NOT EXISTS idx_share_accesses_share ON share_accesses (share_id, accessed_at DESC);
