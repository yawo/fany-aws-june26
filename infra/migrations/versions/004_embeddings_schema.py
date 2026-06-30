"""Create graph embeddings schema.

Revision ID: 004
Revises: 003
Create Date: 2024-01-01 00:00:03.000000

Reference: infra/init/embeddings_schema.sql
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS embeddings (
        ulid            CHAR(26) PRIMARY KEY,
        deal_id         TEXT NOT NULL,
        node_ulid       TEXT NOT NULL,
        embedding       vector(384) NOT NULL,
        model_version   TEXT NOT NULL,
        ts              TIMESTAMPTZ NOT NULL DEFAULT now()
    );

    CREATE INDEX IF NOT EXISTS idx_embeddings_deal ON embeddings (deal_id, ts DESC);
    CREATE INDEX IF NOT EXISTS idx_embeddings_node ON embeddings (node_ulid);
    """)
    # Vector index creation is handled separately as it depends on
    # available extensions (diskann vs ivfflat). See infra/init/embeddings_schema.sql.


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS embeddings CASCADE;")
