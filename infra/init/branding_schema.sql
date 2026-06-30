-- AGENTS_19 branding schema.
-- Owns the brand_configurations / custom_domains / custom_email_templates /
-- brand_assets tables. The organizations table is owned by the admin service
-- (AGENTS_14 admin_schema.sql); the branding service reads organization ids
-- through the brand / domain / template rows it owns (mirrors the
-- AGENTS_16/17/18 billing + teams + integrations store posture).

-- Brand configurations (AGENTS_19 §2.2). One row per organization.
CREATE TABLE IF NOT EXISTS brand_configurations (
    organization_id       CHAR(26) PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    logo_url               VARCHAR(500),
    logo_url_dark          VARCHAR(500),
    primary_color          VARCHAR(7) NOT NULL DEFAULT '#0F172A',
    secondary_color        VARCHAR(7) NOT NULL DEFAULT '#3B82F6',
    accent_color           VARCHAR(7) NOT NULL DEFAULT '#10B981',
    font_family            VARCHAR(100) NOT NULL DEFAULT 'Inter',
    custom_css             TEXT,
    report_footer_text     TEXT,
    report_footer_logo_url VARCHAR(500),
    email_from_name        VARCHAR(100),
    email_reply_to         VARCHAR(255),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Custom domains (AGENTS_19 §2.2). One row per (organization, domain).
CREATE TABLE IF NOT EXISTS custom_domains (
    id                   CHAR(26) PRIMARY KEY,
    organization_id      CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    domain               VARCHAR(255) UNIQUE NOT NULL,
    verification_token   VARCHAR(255) NOT NULL,
    cname_target         VARCHAR(255) NOT NULL,
    verified_at          TIMESTAMPTZ,
    tls_provisioned_at   TIMESTAMPTZ,
    tls_certificate      TEXT,
    tls_private_key_ref  VARCHAR(255),
    status               VARCHAR(50) NOT NULL DEFAULT 'pending',
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_custom_domains_org ON custom_domains(organization_id);
CREATE INDEX IF NOT EXISTS idx_custom_domains_status ON custom_domains(status);
CREATE INDEX IF NOT EXISTS idx_custom_domains_domain ON custom_domains(domain) WHERE status = 'active';

-- Custom email templates (AGENTS_19 §2.2). One row per (org, template_type).
CREATE TABLE IF NOT EXISTS custom_email_templates (
    organization_id   CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    template_type     VARCHAR(50) NOT NULL,
    subject_template TEXT NOT NULL,
    body_template     TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (organization_id, template_type)
);

-- Brand assets (AGENTS_19 §2.2). One row per uploaded logo / branded asset.
CREATE TABLE IF NOT EXISTS brand_assets (
    id              CHAR(26) PRIMARY KEY,
    organization_id CHAR(26) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    asset_type      VARCHAR(50) NOT NULL,
    filename        VARCHAR(255) NOT NULL,
    content_type    VARCHAR(100) NOT NULL,
    size_bytes      INTEGER NOT NULL,
    storage_key     VARCHAR(500) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_brand_assets_org ON brand_assets(organization_id);
CREATE INDEX IF NOT EXISTS idx_brand_assets_type ON brand_assets(organization_id, asset_type);

-- Keep updated_at honest on brand config + email template updates.
CREATE OR REPLACE FUNCTION touch_branding_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_brand_configurations_updated_at ON brand_configurations;
CREATE TRIGGER trg_brand_configurations_updated_at
    BEFORE UPDATE ON brand_configurations
    FOR EACH ROW
    EXECUTE FUNCTION touch_branding_updated_at();

DROP TRIGGER IF EXISTS trg_custom_email_templates_updated_at ON custom_email_templates;
CREATE TRIGGER trg_custom_email_templates_updated_at
    BEFORE UPDATE ON custom_email_templates
    FOR EACH ROW
    EXECUTE FUNCTION touch_branding_updated_at();
