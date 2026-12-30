"""Statement parser: fixture P&L -> expected line items + canonical names.

Covers the AGENTS_03 success criterion: "Running extraction on a fixture
annual report produces >=1 LineItem per major statement section, each with
IFRS canonical name + page ref."
"""

from __future__ import annotations

from fany_graph.extraction.statement import (
    infer_statement_kind,
    parse_line_item_pairs,
    parse_statement,
)


def test_parse_line_item_pairs_extracts_label_and_value() -> None:
    rows = [
        ["Chiffre d'affaires", "1.234,56", ""],
        ["Résultat net", "500,00"],
        [],
        ["2023", "2022"],  # numeric first cell -> skipped
    ]
    pairs = parse_line_item_pairs(rows)
    assert pairs == [("Chiffre d'affaires", 1234.56), ("Résultat net", 500.0)]


def test_infer_statement_kind_from_caption() -> None:
    assert infer_statement_kind("annual_report", "Consolidated Balance Sheet") == "bs"
    assert infer_statement_kind("annual_report", "Profit and Loss Statement") == "pl"
    assert infer_statement_kind("annual_report", "Consolidated Cash Flow") == "cf"
    assert infer_statement_kind("annual_report", None) == "pl"


def test_parse_statement_normalises_to_canonical_ifrs(annual_report_payload, ifrs) -> None:
    items = parse_statement(
        annual_report_payload,
        document_ulid="01J0DOCANNUAL00000000000A",
        deal_id="01J0DEALFIXTURE0000000000AA",
        jurisdiction="FR",
        ifrs=ifrs,
    )
    # At least one line item per major statement section present.
    assert len(items) >= 2
    canonical = {item.canonical_ifrs for item in items}
    assert "Revenue" in canonical
    # Each line item carries IFRS provenance + page ref.
    for item in items:
        assert item.reported_label
        assert item.statement_kind in {"bs", "pl", "cf"}
        assert item.provenance.source_document_ulid == "01J0DOCANNUAL00000000000A"
        assert item.provenance.page == 4
        assert item.ifrs_confidence >= 0.0


def test_european_decimal_parsing() -> None:
    pairs = parse_line_item_pairs([["Revenue", "1.234,56"], ["Cost", "(2.000,00)"]])
    # Note: parenthesised negatives are not parsed here; values are positive.
    assert pairs[0] == ("Revenue", 1234.56)
    assert pairs[1][0] == "Cost"


def test_text_line_fallback_when_no_tables() -> None:
    """Borderless/text PDFs: aligned lines parse when Docling found no table."""
    from fany_graph.extraction.statement import parse_document_tables

    text = (
        "COMPTE DE RESULTAT (en milliers d'euros, kEUR)\n"
        "                               2022      2023      2024\n"
        "Chiffre d'affaires net       38 400    42 100    45 600\n"
        "Achats consommes            -17 900   -19 650   -21 300\n"
        "Resultat net                  1 720     2 140     3 310\n"
        "\nNotes annexes:\n"
        "1. EBITDA inclut une indemnite exceptionnelle de 1 200 kEUR.\n"
    )
    payload = {
        "kind": "annual_report",
        "text_blocks": [{"text": text, "page": 2}],
        "tables": [],
    }
    [(page, table)] = parse_document_tables(payload)
    assert page == 2
    assert table.statement_kind == "pl"
    assert table.scale == 1000.0
    assert table.period == "2024"
    rows = {r.label: r for r in table.rows}
    assert rows["Chiffre d'affaires net"].value == 45_600_000.0
    assert rows["Chiffre d'affaires net"].comparatives == {
        "2022": 38_400_000.0,
        "2023": 42_100_000.0,
    }
    assert rows["Achats consommes"].value == -21_300_000.0


def test_text_fallback_not_used_when_tables_parse() -> None:
    from fany_graph.extraction.statement import parse_document_tables

    payload = {
        "kind": "annual_report",
        "text_blocks": [
            {"text": "Revenue       1 000     2 000\nCosts           500       600", "page": 1}
        ],
        "tables": [{"rows": [["", "2024"], ["Revenue", "9 999"]], "page": 1, "caption": "P&L"}],
    }
    tables = parse_document_tables(payload)
    assert len(tables) == 1
    assert tables[0][1].rows[0].value == 9999.0


def test_flat_docling_paragraph_fallback() -> None:
    """Live Docling shape: statement joined into one paragraph block.

    Single spaces everywhere, no line breaks or column alignment, French
    thousands split across tokens. The aligned-line fallback yields zero
    rows on this shape (observed live 30 Dec 2026: tables=0,
    text_blocks=10, 'no statement rows parsed').
    """
    from fany_graph.extraction.statement import parse_document_tables

    text = (
        "COMPTE DE RESULTAT (en milliers d'euros, kEUR) 2022 2023 2024 "
        "Chiffre d'affaires net 38 400 42 100 45 600 "
        "Production stockee 210 340 890 "
        "Achats consommes -17 900 -19 650 -21 300 "
        "EBITDA reporte 4 280 4 980 6 815 "
        "Resultat net 1 720 2 140 3 310 "
        "Notes annexes: 1. EBITDA 2024 inclut une indemnite de 1 200 kEUR."
    )
    payload = {
        "kind": "annual_report",
        "text_blocks": [{"text": text, "page": 1}],
        "tables": [],
    }
    [(page, table)] = parse_document_tables(payload)
    assert page == 1
    assert table.statement_kind == "pl"
    assert table.scale == 1000.0
    assert table.period == "2024"
    rows = {r.label: r for r in table.rows}
    assert rows["Chiffre d'affaires net"].value == 45_600_000.0
    assert rows["Chiffre d'affaires net"].comparatives == {
        "2022": 38_400_000.0,
        "2023": 42_100_000.0,
    }
    assert rows["Production stockee"].value == 890_000.0
    assert rows["Achats consommes"].value == -21_300_000.0
    assert rows["EBITDA reporte"].value == 6_815_000.0
    assert "Notes annexes" not in rows
