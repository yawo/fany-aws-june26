"""DD M6: data-room inventory metadata columns on ``documents``.

Revision ID: 008
Revises: 007
Create Date: 2026-12-26 00:00:00.000000

Additive and nullable: entity/perimeter, reporting period, currency/units,
language, information status, version/supersession, reviewer-corrected kind
and classification provenance. Unknown metadata stays NULL. Plain VARCHARs
validated in the registry (no new Postgres enums), so the vocabularies can
grow without a migration. ``documents.status`` already exists as a free
string; M6 only changes which lifecycle values the code writes (legacy
``received`` rows are read as ``uploaded``), so no column change is needed.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "008"
down_revision: str | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS: tuple[tuple[str, str], ...] = (
    ("entity_name", "VARCHAR(256)"),
    ("perimeter", "VARCHAR(128)"),
    ("reporting_period", "VARCHAR(32)"),
    ("currency", "VARCHAR(3)"),
    ("units", "VARCHAR(32)"),
    ("language", "VARCHAR(16)"),
    ("information_status", "VARCHAR(32)"),
    ("version_label", "VARCHAR(64)"),
    ("superseded_by_ulid", "VARCHAR(26)"),
    ("corrected_kind", "VARCHAR(32)"),
    ("classification_via", "VARCHAR(16)"),
)


def upgrade() -> None:
    for name, sql_type in _COLUMNS:
        op.execute(f"ALTER TABLE IF EXISTS documents ADD COLUMN IF NOT EXISTS {name} {sql_type}")
    # FK added separately (and idempotently) so re-running on a database that
    # already has the columns from create_all/init SQL does not fail.
    op.execute(
        """
        DO $$ BEGIN
            IF to_regclass('documents') IS NULL THEN
                RETURN;
            END IF;
            ALTER TABLE documents
                ADD CONSTRAINT fk_documents_superseded_by_ulid
                FOREIGN KEY (superseded_by_ulid) REFERENCES documents (ulid);
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS documents DROP CONSTRAINT IF EXISTS fk_documents_superseded_by_ulid")
    for name, _ in reversed(_COLUMNS):
        op.execute(f"ALTER TABLE IF EXISTS documents DROP COLUMN IF EXISTS {name}")
