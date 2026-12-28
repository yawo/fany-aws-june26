"""Migrations must survive a fresh database (found live 28 Dec 2026).

005 altered ``llm_spend_log`` IF EXISTS, then created indexes on it
unguarded: on a fresh Postgres (table created lazily by the tracker via
create_all) ``alembic upgrade head`` died with UndefinedTable. 008 had the
same class on ``documents``. These static guards pin the fix; 001-004
create their tables before indexing, 006/007 were already guarded.
"""

from __future__ import annotations

import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "infra" / "migrations" / "versions"


def _sql(name: str) -> str:
    return (VERSIONS / name).read_text(encoding="utf-8")


def test_005_index_creation_guarded_by_table_existence() -> None:
    sql = _sql("005_llm_spend_attribution.py")
    assert "to_regclass('llm_spend_log') IS NOT NULL" in sql
    guard = sql.index("to_regclass('llm_spend_log')")
    for index in ("ix_llm_spend_log_run_id", "ix_llm_spend_log_deal_id", "ix_llm_spend_log_org_id"):
        assert sql.index(index) > guard, f"{index} created before the existence guard"


def test_008_documents_alters_are_if_exists() -> None:
    sql = _sql("008_document_inventory_metadata.py")
    assert "to_regclass('documents') IS NULL" in sql
    unguarded = re.findall(r"ALTER TABLE (?!IF EXISTS)documents", sql)
    # Only the FK alter inside the to_regclass-guarded DO block may remain.
    assert len(unguarded) == 1
    assert sql.index("to_regclass('documents')") < sql.index("ADD CONSTRAINT")


def test_no_migration_indexes_a_table_it_only_altered_if_exists() -> None:
    for path in sorted(VERSIONS.glob("*.py")):
        sql = path.read_text(encoding="utf-8")
        for table in re.findall(r"ALTER TABLE IF EXISTS (\w+)", sql):
            if f"CREATE TABLE IF NOT EXISTS {table}" in sql:
                continue
            for match in re.finditer(rf"CREATE INDEX IF NOT EXISTS[^;]*ON {table}\b", sql):
                before = sql[: match.start()]
                assert f"to_regclass('{table}')" in before, (
                    f"{path.name}: index on {table} without existence guard"
                )
