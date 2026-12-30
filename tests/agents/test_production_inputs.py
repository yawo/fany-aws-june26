"""A production run loads its inputs from the services and never bills an empty analysis.

The deployed runner once had no graph client and no rules runner: every run
analysed an empty slice, reported ``completed`` and published ``run.finished``
(which billing debits). These pin the wiring and the empty-deal outcome.
"""

from __future__ import annotations

from typing import Any

from fany_agents.harness.runner import AgentsRunner
from fany_agents.specialists import default_registry


class _Bus:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish(self, event: dict[str, Any]) -> None:
        self.events.append(event)


class _Graph:
    def __init__(self, nodes: list[dict[str, Any]]) -> None:
        self.nodes = nodes

    def query(self, *, deal_id: str, depth: int, limit: int) -> dict[str, Any]:
        return {"nodes": self.nodes, "edges": []}


class _Rules:
    def __init__(self) -> None:
        self.calls = 0

    def run(self, deal_id: str, graph_slice: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        return {"adjustments": [], "flags": []}


def test_a_deal_with_nothing_extracted_fails_and_is_not_billed(sqlite_checkpointer: Any) -> None:
    bus, rules = _Bus(), _Rules()
    runner = AgentsRunner(
        registry=default_registry(),
        audit_bus=bus,
        checkpointer=sqlite_checkpointer,
        graph_client=_Graph([{"label": "SourceDocument", "ulid": "D1"}]),
        rules_runner=rules,
    )
    state = runner.start_run("01J0DEALEMPTY000000000001")
    assert state.status == "failed"
    assert not any(e.get("event") == "run.finished" for e in bus.events)
    assert rules.calls == 0


def test_rules_service_json_feeds_the_run(sqlite_checkpointer: Any) -> None:
    rules = _Rules()
    # Flat node shape, as the graph service returns it (props are top-level).
    line = {
        "label": "LineItem",
        "ulid": "01J0LI00000000000000000REV",
        "canonical_ifrs": "Revenue",
        "value": 100.0,
        "period": "2023",
        "statement_kind": "pl",
    }
    runner = AgentsRunner(
        registry=default_registry(),
        audit_bus=_Bus(),
        checkpointer=sqlite_checkpointer,
        graph_client=_Graph([line]),
        rules_runner=rules,
    )
    state = runner.start_run("01J0DEALREV0000000000001")
    assert rules.calls == 1
    assert state.status != "failed"
    assert state.dispatched  # a pl Revenue line must dispatch specialists


def test_empty_deal_failure_reason_is_persisted_in_payload(sqlite_checkpointer: Any) -> None:
    """Regression: live demo run failed with dispatched=[] and NO error in payload.

    The failure transition was recorded after finish() persisted the state,
    so the stored payload carried neither the error nor run.failed.
    """
    runner = AgentsRunner(
        registry=default_registry(),
        audit_bus=_Bus(),
        checkpointer=sqlite_checkpointer,
        graph_client=_Graph([{"label": "SourceDocument", "ulid": "D1"}]),
        rules_runner=_Rules(),
    )
    state = runner.start_run("01J0DEALEMPTY000000000002")
    payload = state.to_dict()
    assert payload["status"] == "failed"
    assert payload["error"] and "no financial statements" in payload["error"]
    assert any(t.get("event") == "run.failed" and t.get("error") for t in payload["transitions"])
    stored = runner.get_run(state.run_id)
    assert stored is not None and stored.error == payload["error"]


def test_zero_agents_dispatched_fails_visibly(sqlite_checkpointer: Any) -> None:
    """LineItems exist but none route to a specialist: never a silent success."""
    bus = _Bus()
    line = {
        "label": "LineItem",
        "ulid": "01J0LI0000000000000000NOTE",
        "canonical_ifrs": "UnmappedThing",
        "statement_kind": "notes",
        "value": 42.0,
    }
    runner = AgentsRunner(
        registry=default_registry(),
        audit_bus=bus,
        checkpointer=sqlite_checkpointer,
        graph_client=_Graph([line]),
        rules_runner=_Rules(),
    )
    state = runner.start_run("01J0DEALNOTE0000000000001")
    assert state.status == "failed"
    assert state.dispatched == []
    assert state.error and "no specialist dispatched" in state.error
    assert "notes" in state.error and "UnmappedThing" in state.error
    assert not any(e.get("event") == "run.finished" for e in bus.events)
    assert any(e.get("event") == "run.failed" and e.get("error") for e in bus.events)


# ci: retrigger (python failure, annotations rate-limited)
