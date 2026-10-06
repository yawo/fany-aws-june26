"""The statement parser on twenty real annual-report pages (REVIEW_OPUS_OCT C3 gate).

``fixtures/real_statement_pages.json`` holds primary-statement pages from
public filings in Belgian Dutch, Dutch, German, French and English, exactly
as Docling emits them (header rows, note columns, ``x € miljoen`` scale
lines, side-by-side balance sheets, sign columns, spaced and bracketed
numbers). The expected values were read independently from each PDF's text
layer. Gate: at least 98% of cells exact, and the parser finds the rows.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fany_graph.extraction.statement import parse_document_tables

FIXTURE = Path(__file__).parent / "fixtures" / "real_statement_pages.json"


def _norm(label: str) -> str:
    label = re.sub(r"(?:^|\s)(?:[IVX]{1,4}|[A-Z]|\d{1,2})\.(?=\s|$)", " ", label)
    label = re.sub(r"^[+\-()\s]+", "", label)
    return re.sub(r"[^a-zà-ÿ]", "", label.lower())


def _score() -> tuple[int, int, int, int, dict[str, int]]:
    corpus = json.loads(FIXTURE.read_text(encoding="utf-8"))
    cells = exact = rows = found = 0
    languages: dict[str, int] = {}
    for doc in corpus["documents"].values():
        payload = {
            "tables": [t for page in doc["pages"].values() for t in page["tables"]],
            "text_blocks": [b for page in doc["pages"].values() for b in page["text_blocks"]],
        }
        parsed: dict[int, dict[str, dict[str, float]]] = {}
        for page_no, table in parse_document_tables(payload):
            for row in table.rows:
                parsed.setdefault(page_no, {}).setdefault(
                    _norm(row.label), {**row.comparatives, str(row.period): row.value}
                )
        for page_no, page in doc["pages"].items():
            got = parsed.get(int(page_no), {})
            languages[doc["language"]] = languages.get(doc["language"], 0) + 1
            for label, periods in page["expected"].items():
                rows += 1
                if label not in got:
                    continue
                found += 1
                for period, want in periods.items():
                    cells += 1
                    have = got[label].get(period)
                    exact += have is not None and abs(have - want) < 0.5
    return cells, exact, rows, found, languages


def test_twenty_real_pages_from_five_jurisdictions() -> None:
    _, _, _, _, languages = _score()
    assert sum(languages.values()) == 20
    assert set(languages) == {"nl", "de", "fr", "en"}  # BE files in Dutch


def test_at_least_98_percent_of_cells_exact() -> None:
    cells, exact, _, _, _ = _score()
    assert cells >= 800
    assert exact / cells >= 0.98, f"{exact}/{cells} cells exact"


def test_the_parser_finds_the_rows() -> None:
    _, _, rows, found, _ = _score()
    assert found / rows >= 0.9, f"{found}/{rows} rows found"
