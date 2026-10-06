"""The init SQL for ingestion-owned tables is generated from the ORM (REVIEW_OPUS_OCT H2).

A hand-written stub of ``deals``/``documents`` in another service's init file
once had a different primary key, so ingestion's ``create_all`` skipped the
tables and every read failed. This test fails if the SQL drifts from the ORM.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INIT = REPO / "infra" / "init"


def test_ingestion_tables_are_defined_only_by_the_generated_file() -> None:
    owners = [
        f.name
        for f in INIT.glob("*.sql")
        if re.search(r"CREATE TABLE IF NOT EXISTS (deals|documents)\b", f.read_text())
    ]
    assert owners == ["01-ingestion_schema.sql"]


def test_generated_sql_has_every_orm_column() -> None:
    from fany_ingestion.models import Base

    sql = (INIT / "01-ingestion_schema.sql").read_text()
    for table in Base.metadata.sorted_tables:
        block = re.search(rf"CREATE TABLE IF NOT EXISTS {table.name} \((.*?)\n\)", sql, re.S)
        assert block, table.name
        for column in table.columns:
            assert re.search(rf"\b{column.name}\b", block.group(1)), (table.name, column.name)


def test_foreign_keys_target_the_ulid_columns() -> None:
    for f in INIT.glob("*.sql"):
        text = f.read_text()
        assert not re.search(r"REFERENCES (deals|documents)\(id\)", text), f.name
