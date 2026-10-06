"""AGENTS_03 disclosure + prior-period enrichment (linker node).

The linker's ``enrich_line_items`` node attaches the structured ``extra``
fields the downstream rules + specialists consume (``prior_value``,
``related_party_amount``, ``one_off``) from the disclosures + prior annual
report the linker already classified. This closes the round-2 review finding
NEW-GAP-1: a production run no longer depends on the test-side helper in
``tests/e2e/_enrichment.py``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fany_graph.ifrs import IFRSNormaliser
from fany_graph.linker.enrichment import enrich_line_items
from fany_graph.registry import GraphRegistry
from fany_graph.store import InMemoryGraphStore

REPO_ROOT = Path(__file__).resolve().parents[2]
IFRS_DATA_ROOT = REPO_ROOT / "data" / "ifrs"


def _registry() -> GraphRegistry:
    return GraphRegistry(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=IFRS_DATA_ROOT))


class _RecordingUpdater:
    """Thin adapter so the enrichment pass can write back through the registry."""

    def __init__(self, registry: GraphRegistry) -> None:
        self._registry = registry
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def update_node_extra(self, ulid: str, extra: dict[str, Any]) -> bool:
        self.calls.append((ulid, dict(extra)))
        return self._registry.update_node_extra(ulid, extra)


def _line_item(ulid: str, doc: str, canonical: str, value: float) -> dict[str, Any]:
    year = re.search(r"20\d{2}", doc)
    return {
        "label": "LineItem",
        "ulid": ulid,
        "source_document_ulid": doc,
        "canonical_ifrs": canonical,
        "value": value,
        "period": year.group(0) if year else None,
    }


def _footnote(ulid: str, doc: str, text: str) -> dict[str, Any]:
    return {
        "label": "Footnote",
        "ulid": ulid,
        "source_document_ulid": doc,
        "name": text[:40],
        "extra": {"text": text},
    }


def _slice(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"nodes": list(nodes), "edges": edges or []}


def test_prior_value_attached_from_previous_annual_report() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    prior = _line_item("01LIREV2016", "01DOCAR2016", "Revenue", 1_300.0)
    current = _line_item("01LIREV2017", "01DOCAR2017", "Revenue", 1_750.3)
    prior_cf = _line_item("01LICF2016", "01DOCAR2016", "CashFlowFromOperatingActivities", 230.0)
    current_cf = _line_item("01LICF2017", "01DOCAR2017", "CashFlowFromOperatingActivities", 180.0)
    slice_ = _slice([prior, current, prior_cf, current_cf])
    enrich_line_items(slice_, updater=updater)
    assert current["extra"]["prior_value"] == 1_300.0
    assert current_cf["extra"]["prior_value"] == 230.0
    # prior_value is not attached to the baseline (no prior annual report).
    assert "prior_value" not in prior.get("extra", {})
    # Persisted through the registry so a re-query sees the derived field.
    assert ("01LIREV2017", {"prior_value": 1_300.0}) in updater.calls
    assert current["extra"]["prior_period"] == "2016"


def test_related_party_amount_attached_to_revenue_via_qualifies_edge() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    revenue = _line_item("01LIREV2017", "01DOCAR2017", "Revenue", 1_750.3)
    footnote = _footnote(
        "01FNRP2017",
        "01DOCAR2017",
        "Note 1: Revenue comprises EUR 400m from related parties in the merchant acquiring segment.",
    )
    # QUALIFIES edge: from=line item, to=footnote (see LinkerGraph._write_edges).
    edges = [{"from": "01LIREV2017", "to": "01FNRP2017", "type": "QUALIFIES"}]
    slice_ = _slice([revenue, footnote], edges)
    enrich_line_items(slice_, updater=updater)
    # Amounts are stored in units, like every line-item value.
    assert revenue["extra"]["related_party_amount"] == 400_000_000.0


def test_related_party_amount_falls_back_to_same_document_revenue() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    revenue = _line_item("01LIREV2017", "01DOCAR2017", "Revenue", 1_750.3)
    footnote = _footnote(
        "01FNRP2017",
        "01DOCAR2017",
        "Related-party revenue: EUR 350m from related parties segment.",
    )
    enrich_line_items(_slice([revenue, footnote]), updater=updater)
    assert revenue["extra"]["related_party_amount"] == 350_000_000.0


def test_one_off_marks_the_line_holding_a_quantified_charge() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    # Expenses are stored negative, in units (fany_config.financials).
    big = _line_item("01LIEX2017A", "01DOCAR2017", "OtherOperatingExpense", -220_000_000.0)
    small = _line_item("01LIEX2017B", "01DOCAR2017", "OtherOperatingExpense", -90_000_000.0)
    footnote = _footnote(
        "01FNRESTR2017",
        "01DOCAR2017",
        "Note: a restructuring charge of EUR 40m is included in other operating expenses.",
    )
    enrich_line_items(_slice([big, small, footnote]), updater=updater)
    assert big["extra"].get("one_off") is True
    assert big["extra"]["one_off_amount"] == 40_000_000.0  # the charge, not the line
    assert "one_off" not in small.get("extra", {})


def test_an_unquantified_impairment_mention_marks_nothing() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    opex = _line_item("01LIEX2017A", "01DOCAR2017", "OtherOperatingExpense", -159_000_000.0)
    footnote = _footnote(
        "01FNIMP2017", "01DOCAR2017", "Goodwill is tested for impairment annually (IAS 36)."
    )
    enrich_line_items(_slice([opex, footnote]), updater=updater)
    assert "one_off" not in opex.get("extra", {})


def test_an_impairment_inside_depreciation_is_not_an_ebitda_add_back() -> None:
    """Wirecard 2018 p.181, verbatim: the charge is in D&A, already below EBITDA."""
    registry = _registry()
    updater = _RecordingUpdater(registry)
    opex = _line_item("01LIEX2018A", "01DOCAR2018", "OtherOperatingExpense", -157_100_000.0)
    footnote = _footnote(
        "01FNIMP2018",
        "01DOCAR2018",
        "Amortisation and depreciation in the fiscal year 2018 included impairments totalling "
        "EUR 12.5 million (previous year: EUR 4.5 million).",
    )
    enrich_line_items(_slice([opex, footnote]), updater=updater)
    assert "one_off" not in opex.get("extra", {})


def test_enrichment_is_idempotent_on_rerun() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    prior = _line_item("01LIREV2016", "01DOCAR2016", "Revenue", 1_300.0)
    current = _line_item("01LIREV2017", "01DOCAR2017", "Revenue", 1_750.3)
    slice_ = _slice([prior, current])
    enrich_line_items(slice_, updater=updater)
    first_calls = list(updater.calls)
    enrich_line_items(slice_, updater=updater)
    # Second run must not re-write any extra keys (idempotent).
    assert updater.calls == first_calls
    assert current["extra"]["prior_value"] == 1_300.0


def test_enrichment_noop_without_prior_period() -> None:
    registry = _registry()
    updater = _RecordingUpdater(registry)
    revenue = _line_item("01LIREVQ1", "01DOCQ1REPORT", "Revenue", 500.0)
    enrich_line_items(_slice([revenue]), updater=updater)
    assert updater.calls == []
    assert "prior_value" not in revenue.get("extra", {})


def test_registry_update_node_extra_merges_additively_and_persists() -> None:
    registry = _registry()
    from fany_graph.schema import NodeLabel

    node, _ = registry.write_entity(
        {
            "label": NodeLabel.LINE_ITEM,
            "ulid": "2E9GG5H6WDQP4HEVKTD2VR0JHB",
            "source_document_ulid": "01DOC2017",
            "page": 4,
            "canonical_ifrs": "Revenue",
            "value": 1_750.3,
            "extra": {"already": True},
        }
    )
    assert registry.update_node_extra(node.ulid, {"prior_value": 1_300.0})
    fetched = registry.store.get_node(node.ulid)
    assert fetched is not None
    assert fetched.extra == {"already": True, "prior_value": 1_300.0}
    # Idempotent: re-attaching an existing key is a no-op.
    assert registry.update_node_extra(node.ulid, {"prior_value": 9_999.0})
    fetched = registry.store.get_node(node.ulid)
    assert fetched is not None
    assert fetched.extra["prior_value"] == 1_300.0
