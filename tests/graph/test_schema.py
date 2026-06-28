"""Schema: write a minimal chain; assert node labels + edge types (AGENTS_02).

Covers the success criterion: "Writing a Company -> ReportingPeriod ->
Statement -> LineItem chain succeeds; reading it back returns the same
structure."
"""

from __future__ import annotations

from fany_graph.schema import (
    EDGE_TYPES,
    NODE_LABELS,
    SCHEMA_VERSION,
    STATEMENT_KINDS,
    EdgeType,
    NodeLabel,
)


def test_schema_constants_are_complete() -> None:
    # AGENTS_02 lists these node types.
    for label in (
        "Company",
        "ReportingPeriod",
        "Statement",
        "LineItem",
        "Footnote",
        "Disclosure",
        "ManagementStatement",
        "Adjustment",
        "Flag",
        "SourceDocument",
        "ExternalSignal",
    ):
        assert label in NODE_LABELS, f"missing node label {label}"
    for edge in (
        "REPORTS",
        "CONTAINS",
        "QUALIFIES",
        "CONTRADICTS",
        "EXPLAINS",
        "ADJUSTED_TO",
        "SOURCED_FROM",
        "REFERS_TO",
    ):
        assert edge in EDGE_TYPES, f"missing edge type {edge}"
    # Statement kinds from AGENTS_02 (bs|pl|cf|notes|md&a|external_signal).
    for kind in ("bs", "pl", "cf", "notes", "md&a", "external_signal"):
        assert kind in STATEMENT_KINDS
    assert SCHEMA_VERSION


def test_chain_writes_and_reads_back(registry) -> None:
    deal_id = "01J0DEAL000000000000000001"
    company = registry.write_chain(deal_id, "ACME GmbH")
    # Read the deal back at depth 2 (Company -> Period -> Statement -> LineItem).
    result = registry.query(deal_id=deal_id, depth=3, limit=50)
    labels = {n["label"] for n in result["nodes"]}
    assert labels == {
        NodeLabel.COMPANY.value,
        NodeLabel.REPORTING_PERIOD.value,
        NodeLabel.STATEMENT.value,
        NodeLabel.LINE_ITEM.value,
    }
    # Edge types present in the returned structure.
    edge_types = {e["type"] for e in result["edges"]}
    assert EdgeType.REPORTS.value in edge_types
    assert EdgeType.CONTAINS.value in edge_types
    # The company we wrote is in the result set.
    assert any(n["ulid"] == company.ulid and n["name"] == "ACME GmbH" for n in result["nodes"])


def test_line_item_carries_canonical_ifrs(registry) -> None:
    registry.write_chain("01J0DEAL000000000000000002", "ACME GmbH")
    result = registry.query(
        deal_id="01J0DEAL000000000000000002", node_label="LineItem", depth=1, limit=10
    )
    assert result["count"] == 1
    line_item = result["nodes"][0]
    assert line_item["canonical_ifrs"] == "Revenue"
    assert line_item["reported_label"] == "Chiffre d'affaires"
    assert line_item["source_document_ulid"]
    assert line_item["page"] == 4
