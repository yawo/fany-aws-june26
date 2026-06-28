"""Graph write API: invalid payload -> 422; valid -> 201; duplicate ULID -> returns existing."""

from __future__ import annotations

from fany_graph import create_app
from fany_graph.registry import GraphRegistry
from fany_graph.store import InMemoryGraphStore
from fastapi.testclient import TestClient

from tests.graph.conftest import DATA_ROOT


def _client(registry: GraphRegistry) -> TestClient:
    return TestClient(create_app(registry=registry))


def _registry() -> GraphRegistry:
    from fany_graph.ifrs import IFRSNormaliser

    return GraphRegistry(store=InMemoryGraphStore(), ifrs=IFRSNormaliser(data_root=DATA_ROOT))


def test_valid_write_returns_201() -> None:
    client = _client(_registry())
    r = client.post(
        "/graph/entities",
        json={"label": "Company", "deal_id": "01J0DEAL00000000000000000A", "name": "ACME"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["label"] == "Company"
    assert body["created"] is True
    assert body["ulid"]
    assert body["schema_version"]


def test_invalid_label_returns_422() -> None:
    client = _client(_registry())
    r = client.post("/graph/entities", json={"label": "NotARealNode", "name": "x"})
    assert r.status_code == 422
    assert "NotARealNode" in r.json()["detail"]


def test_invalid_statement_kind_returns_422() -> None:
    client = _client(_registry())
    r = client.post(
        "/graph/entities",
        json={"label": "Statement", "statement_kind": "not_a_statement"},
    )
    assert r.status_code == 422


def test_missing_label_returns_422() -> None:
    client = _client(_registry())
    r = client.post("/graph/entities", json={"name": "no label here"})
    assert r.status_code == 422


def test_duplicate_ulid_returns_existing() -> None:
    reg = _registry()
    client = _client(reg)
    first = client.post(
        "/graph/entities",
        json={"label": "Company", "name": "ACME", "deal_id": "01J0DEAL00000000000000000B"},
    ).json()
    # Re-post the same ULID -> 200, created=False, same node.
    r = client.post(
        "/graph/entities",
        json={"label": "Company", "ulid": first["ulid"], "name": "ACME"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] is False
    assert body["ulid"] == first["ulid"]


def test_duplicate_ulid_conflicting_label_returns_409() -> None:
    reg = _registry()
    client = _client(reg)
    first = client.post(
        "/graph/entities",
        json={"label": "Company", "name": "ACME", "deal_id": "01J0DEAL00000000000000000C"},
    ).json()
    r = client.post(
        "/graph/entities",
        json={"label": "LineItem", "ulid": first["ulid"], "name": "Revenue"},
    )
    assert r.status_code == 409, r.text


def test_ifrs_normalise_endpoint() -> None:
    client = _client(_registry())
    r = client.post(
        "/ifrs/normalise",
        json={"reported_label": "Chiffre d'affaires", "jurisdiction": "FR", "statement": "pl"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["canonical_ifrs"] == "Revenue"
    assert body["confidence"] >= 0.8
    assert body["status"] == "ok"
    assert body["ifrs_mapping_version"]


def test_ifrs_normalise_unknown_returns_pending_review() -> None:
    client = _client(_registry())
    r = client.post(
        "/ifrs/normalise",
        json={
            "reported_label": "Totally Unknown Weird Line",
            "jurisdiction": "EN",
            "statement": "pl",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["canonical_ifrs"] is None
    assert body["status"] == "pending_review"
    assert body["confidence"] < 0.7


def test_schema_endpoint_lists_node_and_edge_types() -> None:
    client = _client(_registry())
    r = client.get("/schema")
    assert r.status_code == 200
    body = r.json()
    assert "Company" in body["node_labels"]
    assert "LineItem" in body["node_labels"]
    assert "CONTAINS" in body["edge_types"]
    assert "pl" in body["statement_kinds"]
