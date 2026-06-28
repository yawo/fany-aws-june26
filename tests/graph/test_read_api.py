"""Graph read API: GET /graph/query returns nodes+edges; pagination; depth limit; no DB creds."""

from __future__ import annotations

from fany_graph import create_app
from fany_graph.registry import GraphRegistry
from fany_graph.store import InMemoryGraphStore
from fastapi.testclient import TestClient

from tests.graph.conftest import DATA_ROOT


def _client() -> TestClient:
    from fany_graph.ifrs import IFRSNormaliser

    reg = GraphRegistry(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    return TestClient(create_app(registry=reg))


def test_query_returns_nodes_and_edges_for_deal() -> None:
    client = _client()
    # Build a chain via the registry directly (writes anchor nodes).
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.registry import GraphRegistry as Reg

    reg = Reg(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    reg.write_chain("01J0DEAL0000000000000000D", "ACME GmbH")
    client = TestClient(create_app(registry=reg))
    r = client.get("/graph/query", params={"deal_id": "01J0DEAL0000000000000000D", "depth": 3})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] >= 1
    assert body["edges"]
    # Nodes carry only graph properties; no DB credentials leaked.
    for node in body["nodes"]:
        assert "ulid" in node
        assert "password" not in node
        assert "dsn" not in node


def test_query_pagination() -> None:
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.registry import GraphRegistry as Reg

    reg = Reg(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    reg.write_chain("01J0DEAL0000000000000000E", "ACME GmbH")
    client = TestClient(create_app(registry=reg))
    page1 = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL0000000000000000E", "depth": 1, "limit": 2, "offset": 0},
    ).json()
    page2 = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL0000000000000000E", "depth": 1, "limit": 2, "offset": 2},
    ).json()
    assert page1["count"] == 2
    assert page2["count"] <= 2
    # The two pages should not overlap.
    ulids1 = {n["ulid"] for n in page1["nodes"]}
    ulids2 = {n["ulid"] for n in page2["nodes"]}
    assert not (ulids1 & ulids2)


def test_query_depth_limit_enforced() -> None:
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.registry import GraphRegistry as Reg

    reg = Reg(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    reg.write_chain("01J0DEAL0000000000000000F", "ACME GmbH")
    client = TestClient(create_app(registry=reg))
    # depth=0 should return only the roots (no traversal).
    r0 = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL0000000000000000F", "depth": 0, "limit": 50},
    ).json()
    # depth=1+ should reach at least the ReportingPeriod via REPORTS.
    r3 = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL0000000000000000F", "depth": 3, "limit": 50},
    ).json()
    assert r3["count"] >= r0["count"]
    # Server caps absurd depth at MAX_DEPTH (5).
    r_huge = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL0000000000000000F", "depth": 999, "limit": 50},
    ).json()
    assert r_huge["depth"] == 5


def test_query_filters_by_node_type() -> None:
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.registry import GraphRegistry as Reg

    reg = Reg(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    reg.write_chain("01J0DEAL000000000000000010", "ACME GmbH")
    client = TestClient(create_app(registry=reg))
    r = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL000000000000000010", "node_type": "LineItem", "depth": 1},
    ).json()
    assert r["count"] >= 1
    assert all(n["label"] == "LineItem" for n in r["nodes"])


def test_query_empty_deal_returns_empty() -> None:
    client = _client()
    r = client.get("/graph/query", params={"deal_id": "01J0NOPE000000000000000000"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 0
    assert body["nodes"] == []


def test_query_limit_capped() -> None:
    from fany_graph.ifrs import IFRSNormaliser
    from fany_graph.registry import GraphRegistry as Reg

    reg = Reg(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))
    reg.write_chain("01J0DEAL000000000000000011", "ACME GmbH")
    client = TestClient(create_app(registry=reg))
    r = client.get(
        "/graph/query",
        params={"deal_id": "01J0DEAL000000000000000011", "limit": 99999},
    ).json()
    assert r["limit"] == 500
