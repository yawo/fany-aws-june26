"""Add AGENTS_28 attribution columns to llm_spend_log.

Revision ID: 005
Revises: 004
Create Date: 2026-07-09 00:00:00.000000

The tracker's create_all only creates the table when missing; deployments
whose llm_spend_log predates AGENTS_28 need these columns or every insert
fails (and record_call downgrades the failure to a log warning, silently
stopping all cost persistence).
"""
from collections.abc import Sequence

from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE IF EXISTS llm_spend_log
        ADD COLUMN IF NOT EXISTS run_id  VARCHAR(64),
        ADD COLUMN IF NOT EXISTS deal_id VARCHAR(64),
        ADD COLUMN IF NOT EXISTS org_id  VARCHAR(64),
        ADD COLUMN IF NOT EXISTS product VARCHAR(32);

    -- Fresh databases have no llm_spend_log yet (the tracker creates it
    -- lazily via create_all, already carrying these columns and indexes),
    -- and CREATE INDEX has no IF EXISTS for the table itself: guard it.
    DO $$ BEGIN
        IF to_regclass('llm_spend_log') IS NOT NULL THEN
            CREATE INDEX IF NOT EXISTS ix_llm_spend_log_run_id  ON llm_spend_log (run_id);
            CREATE INDEX IF NOT EXISTS ix_llm_spend_log_deal_id ON llm_spend_log (deal_id);
            CREATE INDEX IF NOT EXISTS ix_llm_spend_log_org_id  ON llm_spend_log (org_id);
        END IF;
    END $$;
    """)


def downgrade() -> None:
    op.execute("""
    ALTER TABLE IF EXISTS llm_spend_log
        DROP COLUMN IF EXISTS run_id,
        DROP COLUMN IF EXISTS deal_id,
        DROP COLUMN IF EXISTS org_id,
        DROP COLUMN IF EXISTS product;
    """)
