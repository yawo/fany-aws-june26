"""test_incremental: blast-radius re-run only touches affected specialists (AGENTS_23)."""

from __future__ import annotations

from fany_agents import create_app
from fany_agents.incremental import blast_radius, filter_slice_to_specialists
from fastapi.testclient import TestClient

from tests.agents.conftest import StubSpecialist, bs_graph, pl_graph

DEAL = "01J0DEAL000000000000000001"


def _combined_graph() -> dict:
    g = pl_graph()
    g["nodes"] = g["nodes"] + bs_graph()["nodes"]
    return g


def _client(runner, registry) -> TestClient:
    for name in ("expense", "revenue", "balance_sheet", "working_capital"):
        registry.register(StubSpecialist(name, confidence=0.9, adjustments=1))
    return TestClient(create_app(runner=runner))


# ---- unit: the heuristic --------------------------------------------------


def test_blast_radius_maps_doc_type_to_specialists() -> None:
    assert blast_radius(["income_statement"]) == {"expense", "revenue"}
    assert blast_radius(["balance_sheet"]) == {"balance_sheet", "working_capital"}


def test_blast_radius_full_rerun_on_unknown_or_wide() -> None:
    assert blast_radius(["something_unmapped"]) is None
    assert blast_radius(["income_statement", "balance_sheet", "cash_flow", "contract"]) is None


def test_filter_slice_keeps_only_affected_line_items() -> None:
    pruned = filter_slice_to_specialists(_combined_graph(), {"expense", "revenue"})
    kinds = {n.get("statement_kind") for n in pruned["nodes"] if n.get("label") == "LineItem"}
    assert kinds == {"pl"}  # bs line items dropped


def test_filter_keeps_canonically_routed_item_without_statement_kind() -> None:
    # A line item with NO statement_kind but canonical_ifrs='Revenue' still
    # routes to 'revenue' in the router, so the pruner must keep it (regression:
    # the old shadow map only checked statement_kind and dropped it).
    g = {
        "nodes": [
            {"ulid": "L1", "label": "LineItem", "canonical_ifrs": "Revenue"},  # no statement_kind
            {"ulid": "L2", "label": "LineItem", "canonical_ifrs": "Goodwill", "statement_kind": ""},
        ],
        "edges": [],
    }
    kept = {n["ulid"] for n in filter_slice_to_specialists(g, {"revenue"})["nodes"]}
    assert "L1" in kept  # canonically routed to revenue -> kept
    assert "L2" not in kept  # Goodwill routes to balance_sheet -> dropped


# ---- integration: fewer agents dispatched --------------------------------


def test_incremental_rerun_dispatches_fewer_agents(runner, registry) -> None:
    client = _client(runner, registry)

    full = client.post(f"/agents/run?deal_id={DEAL}", json={"graph_slice": _combined_graph()})
    full_dispatched = set(client.get(f"/agents/runs/{full.json()['run_id']}").json()["dispatched"])
    assert {"expense", "revenue", "balance_sheet", "working_capital"} <= full_dispatched

    incr = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={"graph_slice": _combined_graph(), "changed_document_types": ["income_statement"]},
    )
    incr_dispatched = set(client.get(f"/agents/runs/{incr.json()['run_id']}").json()["dispatched"])
    # Only the income-statement specialists re-ran — not the balance-sheet ones.
    assert incr_dispatched == {"expense", "revenue"}
    assert len(incr_dispatched) < len(full_dispatched)


def test_wide_change_falls_back_to_full_rerun(runner, registry) -> None:
    client = _client(runner, registry)
    r = client.post(
        f"/agents/run?deal_id={DEAL}",
        json={
            "graph_slice": _combined_graph(),
            # Unknown type -> conservative full re-run (all specialists).
            "changed_document_types": ["mystery_doc"],
        },
    )
    dispatched = set(client.get(f"/agents/runs/{r.json()['run_id']}").json()["dispatched"])
    assert {"expense", "revenue", "balance_sheet", "working_capital"} <= dispatched
