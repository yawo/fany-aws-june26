"""Router: routes statement types to the right specialist stubs (AGENTS_05).

AGENTS_05 success criterion: "Routing selects the correct specialist stubs
given statement types (test with stub agents)."

- A BS entity routes to the balance-sheet specialist stub.
- A P&L entity routes to the expense + revenue specialists.
- A run with no specialists registered still completes with a valid (empty)
  AdjustedFinancials.
"""

from __future__ import annotations

from tests.agents.conftest import StubSpecialist, bs_graph, pl_graph


def test_bs_entity_routes_to_balance_sheet_specialist(runner, registry) -> None:
    registry.register(StubSpecialist("balance_sheet", confidence=0.9, flags=1))
    state = runner.start_run("01J0DEAL000000000000000001", graph_slice=bs_graph())
    assert state.status == "completed"
    assert "balance_sheet" in state.dispatched
    af = state.adjusted_financials
    assert af is not None
    assert af["status"] == "completed"
    assert any(f["agent_name"] == "balance_sheet" for f in af["flags"])


def test_pl_entity_routes_to_expense_and_revenue_specialists(runner, registry) -> None:
    registry.register(StubSpecialist("expense", confidence=0.8, adjustments=1))
    registry.register(StubSpecialist("revenue", confidence=0.85, flags=1))
    state = runner.start_run("01J0DEAL000000000000000002", graph_slice=pl_graph())
    assert state.status == "completed"
    assert "expense" in state.dispatched
    assert "revenue" in state.dispatched
    af = state.adjusted_financials
    assert af is not None
    agent_names = {a["agent_name"] for a in af["adjustments"] if a.get("agent_name")}
    assert "expense" in agent_names
    flag_agents = {f["agent_name"] for f in af["flags"] if f.get("agent_name")}
    assert "revenue" in flag_agents


def test_run_with_no_specialists_completes_with_empty_contract(runner) -> None:
    state = runner.start_run("01J0DEAL000000000000000003", graph_slice=pl_graph())
    assert state.status == "completed"
    af = state.adjusted_financials
    assert af is not None
    # Structure is valid even with no specialist outputs.
    assert af["adjustments"] == []
    assert af["flags"] == []
    assert af["reported"]["deal_id"] == "01J0DEAL000000000000000003"
    assert af["adjusted"]["deal_id"] == "01J0DEAL000000000000000003"
    assert 0.0 <= af["confidence"] <= 1.0


def test_management_statement_routes_to_management_specialist(runner, registry) -> None:
    registry.register(StubSpecialist("management", confidence=0.7, flags=1))
    graph = {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000REV",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "reported_label": "Revenue",
                "value": 1.0,
                "currency": "EUR",
                "statement_kind": "pl",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 1,
            },
            {
                "ulid": "01J0MS0000000000000000001",
                "label": "ManagementStatement",
                "name": "We grew revenue 20%",
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 2,
                "extra": {"text": "We grew revenue 20%"},
            },
        ],
        "edges": [],
    }
    state = runner.start_run("01J0DEAL000000000000000004", graph_slice=graph)
    assert "management" in state.dispatched
    af = state.adjusted_financials
    assert af is not None
    assert any(f["agent_name"] == "management" for f in af["flags"])
