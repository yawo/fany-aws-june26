-- AGENTS_17 teams schema.
-- Owns the teams / team_members / permissions / role_permissions /
-- team_permissions tables and the deals.team_id link. The organizations table
-- is owned by the admin service (AGENTS_14 admin_schema.sql); the users table
-- is owned by the auth service (AGENTS_15 auth_schema.sql). The teams service
-- reads user + org ids through the membership + team rows it owns (mirrors the
-- AGENTS_16 billing store posture: hermetic seeds so the service is usable
-- without a live auth/admin service).

CREATE TABLE IF NOT EXISTS teams (
    id               CHAR(26) PRIMARY KEY,
    organization_id  CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name             VARCHAR(255) NOT NULL,
    description     TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(organization_id, name)
);

CREATE INDEX IF NOT EXISTS idx_teams_org ON teams(organization_id);

CREATE TABLE IF NOT EXISTS team_members (
    team_id     CHAR(26) NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    user_id     CHAR(26) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        VARCHAR(50) NOT NULL DEFAULT 'member'
                CHECK (role IN ('member','lead')),
    joined_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_active_at TIMESTAMPTZ,
    PRIMARY KEY (team_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_team_members_user ON team_members(user_id);

CREATE TABLE IF NOT EXISTS permissions (
    id           CHAR(26) PRIMARY KEY,
    name         VARCHAR(100) UNIQUE NOT NULL,
    category     VARCHAR(50) NOT NULL,
    description  TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_name      VARCHAR(50) NOT NULL,
    permission_id  CHAR(26) NOT NULL REFERENCES permissions(id),
    PRIMARY KEY (role_name, permission_id)
);

CREATE TABLE IF NOT EXISTS team_permissions (
    team_id       CHAR(26) NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    permission_id CHAR(26) NOT NULL REFERENCES permissions(id),
    PRIMARY KEY (team_id, permission_id)
);

-- Add team_id to deals (AGENTS_17 §2.2). The deals table is owned by the
-- ingestion service (AGENTS_01); the teams service keeps a mirror of the
-- deal -> team link so the hermetic in-memory service answers without a live
-- ingestion service. The postgres backend fans the update out to ingestion
-- (UPDATE deals SET team_id = ... ) in production.
ALTER TABLE deals ADD COLUMN IF NOT EXISTS team_id CHAR(26) REFERENCES teams(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_deals_team ON deals(team_id);

-- Keep updated_at honest on team updates.
CREATE OR REPLACE FUNCTION touch_teams_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_teams_updated_at ON teams;
CREATE TRIGGER trg_teams_updated_at
    BEFORE UPDATE ON teams
    FOR EACH ROW
    EXECUTE FUNCTION touch_teams_updated_at();

-- Seed the closed permission vocabulary + the role -> permission matrix so the
-- teams service is usable immediately (mirrors the AGENTS_14/16 seed posture).
INSERT INTO permissions (id, name, category, description) VALUES
  ('01HPERM0000000000000000001', 'deals.read',         'deals',     'View team deals'),
  ('01HPERM0000000000000000002', 'deals.write',        'deals',     'Create and edit team deals'),
  ('01HPERM0000000000000000003', 'deals.delete',       'deals',     'Delete team deals'),
  ('01HPERM0000000000000000004', 'deals.export',       'deals',     'Export deal analysis'),
  ('01HPERM0000000000000000005', 'members.read',       'members',   'View team members'),
  ('01HPERM0000000000000000006', 'members.invite',     'members',   'Invite new team members'),
  ('01HPERM0000000000000000007', 'members.remove',     'members',   'Remove team members'),
  ('01HPERM0000000000000000008', 'members.manage_role','members',   'Change member roles'),
  ('01HPERM0000000000000000009', 'analyses.read',      'analyses',  'View analyses'),
  ('01HPERM0000000000000000010', 'analyses.run',       'analyses',  'Run new analyses'),
  ('01HPERM0000000000000000011', 'documents.upload',   'documents', 'Upload documents'),
  ('01HPERM0000000000000000012', 'documents.delete',   'documents', 'Delete documents')
ON CONFLICT (name) DO NOTHING;

-- Member role: view/create/edit deals, export, run analyses, upload docs.
INSERT INTO role_permissions (role_name, permission_id)
SELECT 'member', id FROM permissions WHERE name IN (
  'deals.read','deals.write','deals.export','members.read',
  'analyses.read','analyses.run','documents.upload'
)
ON CONFLICT DO NOTHING;

-- Lead role: member permissions + deal delete + member management + doc delete.
INSERT INTO role_permissions (role_name, permission_id)
SELECT 'lead', id FROM permissions WHERE name IN (
  'deals.read','deals.write','deals.delete','deals.export',
  'members.read','members.invite','members.remove','members.manage_role',
  'analyses.read','analyses.run','documents.upload','documents.delete'
)
ON CONFLICT DO NOTHING;
