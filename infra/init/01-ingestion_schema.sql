-- Ingestion-owned tables (deals, documents, documents_checklist), generated
-- from fany_ingestion.models so the SQL cannot drift from the ORM
-- (REVIEW_OPUS_OCT H2: an admin_schema.sql stub of these tables with a
-- different shape broke every ingestion read on a fresh database).
-- Runs before the other schemas, which reference deals(ulid)/documents(ulid).
-- Regenerate: see tests/infra/test_ingestion_schema.py.

DO $$ BEGIN CREATE TYPE deal_status AS ENUM ('pending', 'in_progress', 'completed'); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN CREATE TYPE document_kind AS ENUM ('annual_report', 'interim', 'management_letter', 'audit_opinion', 'covenant_compliance', 'news', 'other'); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS deals (
	id SERIAL NOT NULL, 
	ulid VARCHAR(26) NOT NULL, 
	client_id VARCHAR(64) NOT NULL, 
	status deal_status NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_deals_ulid UNIQUE (ulid), 
	CONSTRAINT ck_deals_status CHECK (status IN ('pending','in_progress','completed'))
);

CREATE INDEX IF NOT EXISTS ix_deals_client_id ON deals (client_id);

CREATE UNIQUE INDEX IF NOT EXISTS ix_deals_ulid ON deals (ulid);

CREATE TABLE IF NOT EXISTS documents (
	id SERIAL NOT NULL, 
	ulid VARCHAR(26) NOT NULL, 
	client_id VARCHAR(64) NOT NULL, 
	deal_id VARCHAR(26), 
	filename VARCHAR(512) NOT NULL, 
	mime VARCHAR(128) NOT NULL, 
	kind document_kind NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	storage_key VARCHAR(512) NOT NULL, 
	extraction_key VARCHAR(512), 
	encryption_key_id VARCHAR(64) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	extracted_at TIMESTAMP WITH TIME ZONE, 
	classification_confidence FLOAT, 
	entity_name VARCHAR(256), 
	perimeter VARCHAR(128), 
	reporting_period VARCHAR(32), 
	currency VARCHAR(3), 
	units VARCHAR(32), 
	language VARCHAR(16), 
	information_status VARCHAR(32), 
	version_label VARCHAR(64), 
	superseded_by_ulid VARCHAR(26), 
	corrected_kind VARCHAR(32), 
	classification_via VARCHAR(16), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_documents_ulid UNIQUE (ulid), 
	CONSTRAINT uq_documents_deal_sha256 UNIQUE (deal_id, sha256), 
	FOREIGN KEY(deal_id) REFERENCES deals (ulid), 
	FOREIGN KEY(superseded_by_ulid) REFERENCES documents (ulid)
);

CREATE INDEX IF NOT EXISTS ix_documents_deal_id ON documents (deal_id);

CREATE INDEX IF NOT EXISTS ix_documents_client_id ON documents (client_id);

CREATE INDEX IF NOT EXISTS ix_documents_sha256 ON documents (sha256);

CREATE INDEX IF NOT EXISTS ix_documents_deal_kind ON documents (deal_id, kind);

CREATE UNIQUE INDEX IF NOT EXISTS ix_documents_ulid ON documents (ulid);

CREATE TABLE IF NOT EXISTS documents_checklist (
	id SERIAL NOT NULL, 
	deal_id VARCHAR(26) NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	document_ulid VARCHAR(26), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_checklist_deal_kind UNIQUE (deal_id, kind), 
	FOREIGN KEY(deal_id) REFERENCES deals (ulid), 
	FOREIGN KEY(document_ulid) REFERENCES documents (ulid)
);

CREATE INDEX IF NOT EXISTS ix_documents_checklist_deal_id ON documents_checklist (deal_id);

CREATE INDEX IF NOT EXISTS ix_checklist_deal_status ON documents_checklist (deal_id, status);
