"""Integration: FalkorDBGraphStore mirrors InMemoryGraphStore (AGENTS_02/03).

Gated by ``REQUIRES_INFRA=1`` because it needs the live FalkorDB container
(``fany-falkordb``, ``redis://localhost:7379``) and the ``falkordb`` python
client which is installed only in the graph container (its redis>=7.1 pin is
incompatible with the workspace's arq pin). Mirrors the rules/audit services'
infra-gated integration pattern: asserts the live store round-trips a node +
edge + the AGENTS_03 enrichment merge so the §6 "services have an integration
test against real containers" bar is met for the graph service.
"""

from __future__ import annotations

import os

import pytest
from fany_config import get_settings
from fany_graph.registry import GraphRegistry
from fany_graph.schema import EdgeType, NodeLabel
from fany_graph.store import FalkorDBGraphStore

pytestmark = pytest.mark.integration


@pytest.fixture
def store() -> FalkorDBGraphStore:
    settings = get_settings()
    store = FalkorDBGraphStore(falkordb_url=settings.falkordb_url, graph_name="fany_test")
    # Start each test from a clean graph so the round-trip is deterministic.
    graph = store._connect()
    graph.query("MATCH (n) DETACH DELETE n")
    return store


@pytest.fixture
def registry(store: FalkorDBGraphStore) -> GraphRegistry:
    from pathlib import Path

    from fany_graph.ifrs import IFRSNormaliser

    repo_root = Path(__file__).resolve().parents[2]
    return GraphRegistry(store=store, ifrs=IFRSNormaliser(data_root=repo_root / "data" / "ifrs"))


def _li_payload(
    ulid: str, value: float, extra: dict[str, object] | None = None
) -> dict[str, object]:
    payload: dict[str, object] = {
        "label": NodeLabel.LINE_ITEM,
        "ulid": ulid,
        "deal_id": "01J0DEA1GRAPH000000000001",
        "name": "Revenue",
        "value": value,
        "currency": "EUR",
        "canonical_ifrs": "Revenue",
        "reported_label": "Umsatzerlöse",
        "ifrs_confidence": 1.0,
        "ifrs_rule_id": "de.revenue.1",
        "jurisdiction": "DE",
        "source_document_ulid": "01J0DOCGRAPH00000000000001",
        "page": 4,
        "extractor_version": "fany-extract-0.2",
    }
    if extra:
        payload["extra"] = extra
    return payload


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_write_node_and_get_node_round_trip(store: FalkorDBGraphStore) -> None:
    from fany_graph.schema import validate_node

    node = validate_node("LineItem", _li_payload("01J0XYVEGRAPH0000000000001", 1_750.3))
    store.write_node(node)
    fetched = store.get_node(node.ulid)
    assert fetched is not None
    assert fetched.ulid == node.ulid
    assert fetched.canonical_ifrs == "Revenue"
    assert fetched.value == 1_750.3


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_write_edge_round_trip(store: FalkorDBGraphStore) -> None:
    from fany_graph.schema import validate_node

    src = validate_node("LineItem", _li_payload("01J0XYVEGRAPH0000000000002", 1_750.3))
    dst = validate_node("Footnote", _li_payload("01J0XYVEGRAPHFN00000000002", 0.0))
    store.write_node(src)
    store.write_node(dst)
    store.write_edge(src.ulid, dst.ulid, EdgeType.QUALIFIES, props={"confidence": 0.85})
    edges = store.edges_from(src.ulid, edge_type=EdgeType.QUALIFIES)
    assert edges
    assert edges[0]["to"] == dst.ulid
    assert edges[0]["type"] == "QUALIFIES"
    assert edges[0]["confidence"] == 0.85


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_update_node_extra_merges_additively_and_persists(store: FalkorDBGraphStore) -> None:
    from fany_graph.schema import validate_node

    node = validate_node(
        "LineItem", _li_payload("01J0XYVEGRAPH0000000000003", 1_750.3, extra={"already": True})
    )
    store.write_node(node)
    assert store.update_node_extra(node.ulid, {"prior_value": 1_300.0})
    fetched = store.get_node(node.ulid)
    assert fetched is not None
    assert fetched.extra["already"] is True
    assert fetched.extra["prior_value"] == 1_300.0


@pytest.mark.skipif(
    os.environ.get("REQUIRES_INFRA") != "1",
    reason="set REQUIRES_INFRA=1 to run infra-gated tests",
)
def test_registry_link_writes_qualifies_edge(registry: GraphRegistry) -> None:
    from fany_graph.schema import validate_node

    src = validate_node("LineItem", _li_payload("01J0XYVEGRAPH0000000000004", 1_750.3))
    dst = validate_node("Footnote", _li_payload("01J0XYVEGRAPHFN00000000004", 0.0))
    registry.store.write_node(src)
    registry.store.write_node(dst)
    registry.link(src.ulid, dst.ulid, EdgeType.QUALIFIES, confidence=0.9, quote="comprises")
    edges = registry.store.edges_from(src.ulid, edge_type=EdgeType.QUALIFIES)
    assert edges
    assert edges[0]["confidence"] == 0.9
    assert edges[0]["quote"] == "comprises"


def test_nested_extra_and_directed_edges_survive_query(store: FalkorDBGraphStore) -> None:
    """The engine's slice read: label, nested extra (comparatives) and edge direction.

    FalkorDB rejects map properties outright, so every LineItem carrying
    ``extra.comparatives`` once failed to write and deployed runs saw nothing.
    """
    from fany_graph.schema import validate_node

    deal = "01J0XYVEGRAPHDEA100000000"
    line = validate_node(
        "LineItem",
        {
            **_li_payload(
                "01J0XYVEGRAPH0000000000010",
                412_613_000.0,
                extra={"scale": 1000, "comparatives": {"2016": 307_000_000.0}},
            ),
            "deal_id": deal,
        },
    )
    other = validate_node(
        "LineItem", {**_li_payload("01J0XYVEGRAPH0000000000011", 1.0), "deal_id": deal}
    )
    store.write_node(line)
    store.write_node(other)
    store.write_edge(line.ulid, other.ulid, EdgeType.QUALIFIES)
    result = store.query(deal_id=deal, depth=3, limit=500)
    by_ulid = {n["ulid"]: n for n in result["nodes"]}
    assert by_ulid[line.ulid]["label"] == "LineItem"
    assert by_ulid[line.ulid]["extra"]["comparatives"] == {"2016": 307_000_000.0}
    assert result["edges"] == [{"from": line.ulid, "to": other.ulid, "type": "QUALIFIES"}]
