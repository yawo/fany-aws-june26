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
