"""Create audit schema (audit_events, audit_feedback).

Revision ID: 002
Revises: 001
Create Date: 2024-01-01 00:00:01.000000

Reference: infra/init/audit_schema.sql
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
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
    CREATE INDEX IF NOT EXISTS idx_audit_events_source_refs ON audit_events USING GIN (source_refs);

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
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS audit_feedback CASCADE;")
    op.execute("DROP TABLE IF EXISTS audit_events CASCADE;")
