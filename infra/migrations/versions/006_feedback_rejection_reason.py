"""Add rejection_reason to the feedback tables (REVIEW_OPUS_OCT H3).

Revision ID: 006
Revises: 005
Create Date: 2026-10-05 00:00:00.000000

Separates "the input was misread" (extraction_error) from "the call was
wrong" (judgment_disagreement): only the latter stages rule versions or feeds
the training export.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "006"
down_revision: str | None = "005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECK = "CHECK (rejection_reason IN ('extraction_error','judgment_disagreement'))"


def upgrade() -> None:
    for table in ("audit_feedback", "rule_feedback"):
        op.execute(
            f"ALTER TABLE IF EXISTS {table} ADD COLUMN IF NOT EXISTS rejection_reason TEXT {_CHECK}"
        )


def downgrade() -> None:
    for table in ("audit_feedback", "rule_feedback"):
        op.execute(f"ALTER TABLE IF EXISTS {table} DROP COLUMN IF EXISTS rejection_reason")
