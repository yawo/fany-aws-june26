"""Replace the stub deals/documents tables with ingestion's real shape.

Revision ID: 007
Revises: 006
Create Date: 2026-10-06 00:00:00.000000

admin_schema.sql used to create ``deals``/``documents`` with an ``id`` key
"on ingestion's behalf"; ingestion's ORM keys them on ``ulid``, so its
``create_all`` skipped the existing tables and every document read failed.
On a database still carrying the stubs (no ``ulid`` column) this drops them
when they are empty, so ingestion recreates them on its next start
(``infra/init/01-ingestion_schema.sql`` covers fresh databases). Non-empty
stubs are left alone and the migration fails loudly: that data needs a person.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "007"
down_revision: str | None = "006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
    DO $$
    DECLARE stub boolean;
    BEGIN
        SELECT NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name = 'documents' AND column_name = 'ulid'
        ) AND EXISTS (
            SELECT 1 FROM information_schema.tables WHERE table_name = 'documents'
        ) INTO stub;
        IF stub THEN
            IF EXISTS (SELECT 1 FROM documents) OR EXISTS (SELECT 1 FROM deals) THEN
                RAISE EXCEPTION 'stub deals/documents tables hold rows; migrate them by hand';
            END IF;
            ALTER TABLE IF EXISTS data_room_documents
                DROP CONSTRAINT IF EXISTS data_room_documents_fany_document_id_fkey;
            DROP TABLE documents;
            DROP TABLE IF EXISTS deals CASCADE;
        END IF;
    END $$;
    """)


def downgrade() -> None:
    # The stub shape was a bug; there is nothing to restore.
    pass
