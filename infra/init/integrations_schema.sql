-- AGENTS_18 integrations schema.
-- Owns the webhooks / webhook_deliveries / data_room_connections /
-- data_room_documents / api_keys / api_key_usage tables. The organizations
-- table is owned by the admin service (AGENTS_14 admin_schema.sql); the users
-- table is owned by the auth service (AGENTS_15 auth_schema.sql); the
-- documents table is owned by the ingestion service (AGENTS_01). The
-- integrations service reads user + org + document ids through the rows it
-- owns (mirrors the AGENTS_16/17 billing + teams store posture).

-- Webhooks (AGENTS_18 §2.2).
CREATE TABLE IF NOT EXISTS webhooks (
    id               CHAR(26) PRIMARY KEY,
    organization_id  CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name             VARCHAR(255) NOT NULL,
    url              VARCHAR(500) NOT NULL,
    secret           VARCHAR(255) NOT NULL,
    events           JSONB NOT NULL,
    enabled          BOOLEAN NOT NULL DEFAULT TRUE,
    last_triggered_at TIMESTAMPTZ,
    last_status      INTEGER,
    failure_count    INTEGER NOT NULL DEFAULT 0,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhooks_org ON webhooks(organization_id);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id               CHAR(26) PRIMARY KEY,
    webhook_id       CHAR(26) NOT NULL REFERENCES webhooks(id) ON DELETE CASCADE,
    event_type       VARCHAR(100) NOT NULL,
    payload          JSONB NOT NULL,
    response_status  INTEGER,
    response_body    TEXT,
    delivered_at     TIMESTAMPTZ,
    attempts         INTEGER NOT NULL DEFAULT 1,
    next_retry_at    TIMESTAMPTZ,
    error_message    TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_webhook ON webhook_deliveries(webhook_id);
CREATE INDEX IF NOT EXISTS idx_webhook_deliveries_retry ON webhook_deliveries(next_retry_at)
    WHERE next_retry_at IS NOT NULL;

-- Data room connections (AGENTS_18 §2.2).
CREATE TABLE IF NOT EXISTS data_room_connections (
    id               CHAR(26) PRIMARY KEY,
    organization_id  CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    provider         VARCHAR(50) NOT NULL,
    name             VARCHAR(255) NOT NULL,
    credentials_ref  VARCHAR(255) NOT NULL,
    config           JSONB NOT NULL DEFAULT '{}',
    last_sync_at     TIMESTAMPTZ,
    sync_status      VARCHAR(50) NOT NULL DEFAULT 'never',
    sync_error       TEXT,
    enabled          BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(organization_id, name)
);

CREATE INDEX IF NOT EXISTS idx_dataroom_connections_org ON data_room_connections(organization_id);

CREATE TABLE IF NOT EXISTS data_room_documents (
    id                CHAR(26) PRIMARY KEY,
    connection_id     CHAR(26) NOT NULL REFERENCES data_room_connections(id) ON DELETE CASCADE,
    external_id       VARCHAR(255) NOT NULL,
    name              VARCHAR(500) NOT NULL,
    path              VARCHAR(1000),
    size_bytes        BIGINT,
    mime_type         VARCHAR(100),
    last_modified_at  TIMESTAMPTZ,
    synced_at         TIMESTAMPTZ NOT NULL,
    fany_document_id  VARCHAR(26) REFERENCES documents(ulid),
    UNIQUE (connection_id, external_id)
);

CREATE INDEX IF NOT EXISTS idx_dataroom_docs_connection ON data_room_documents(connection_id);
CREATE INDEX IF NOT EXISTS idx_dataroom_docs_unsynced ON data_room_documents(connection_id)
    WHERE fany_document_id IS NULL;

-- API keys (AGENTS_18 §2.2).
CREATE TABLE IF NOT EXISTS api_keys (
    id           CHAR(26) PRIMARY KEY,
    user_id      CHAR(26) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         VARCHAR(255) NOT NULL,
    key_hash     VARCHAR(255) NOT NULL,
    key_prefix   VARCHAR(8) NOT NULL,
    scopes       JSONB NOT NULL DEFAULT '[]',
    expires_at   TIMESTAMPTZ,
    last_used_at TIMESTAMPTZ,
    enabled      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_api_keys_prefix ON api_keys(key_prefix);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);

CREATE TABLE IF NOT EXISTS api_key_usage (
    id               CHAR(26) PRIMARY KEY,
    api_key_id       CHAR(26) NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    endpoint         VARCHAR(255) NOT NULL,
    method           VARCHAR(10) NOT NULL,
    status_code      INTEGER NOT NULL,
    response_time_ms INTEGER,
    ip_address       INET,
    user_agent       TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_api_key_usage_key ON api_key_usage(api_key_id);
CREATE INDEX IF NOT EXISTS idx_api_key_usage_created ON api_key_usage(created_at);

-- Keep updated_at honest on webhook + data room connection updates.
CREATE OR REPLACE FUNCTION touch_integrations_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_webhooks_updated_at ON webhooks;
CREATE TRIGGER trg_webhooks_updated_at
    BEFORE UPDATE ON webhooks
    FOR EACH ROW
    EXECUTE FUNCTION touch_integrations_updated_at();

DROP TRIGGER IF EXISTS trg_dataroom_connections_updated_at ON data_room_connections;
CREATE TRIGGER trg_dataroom_connections_updated_at
    BEFORE UPDATE ON data_room_connections
    FOR EACH ROW
    EXECUTE FUNCTION touch_integrations_updated_at();
