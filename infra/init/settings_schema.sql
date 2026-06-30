-- AGENTS_13 user preferences schema.
-- One row per user; sections stored as JSONB so the Pydantic preference
-- models can evolve without a migration for additive fields. Writes are
-- UPSERTs (POST /settings/<section> merges into the persisted section).

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id            CHAR(26) PRIMARY KEY,
    notifications      JSONB NOT NULL DEFAULT '{}'::jsonb,
    analysis_defaults  JSONB NOT NULL DEFAULT '{}'::jsonb,
    export_formats     JSONB NOT NULL DEFAULT '{}'::jsonb,
    appearance         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Keep updated_at honest on UPSERTs done by the settings service.
CREATE OR REPLACE FUNCTION touch_user_preferences_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_user_preferences_updated_at ON user_preferences;
CREATE TRIGGER trg_user_preferences_updated_at
    BEFORE UPDATE ON user_preferences
    FOR EACH ROW
    EXECUTE FUNCTION touch_user_preferences_updated_at();
