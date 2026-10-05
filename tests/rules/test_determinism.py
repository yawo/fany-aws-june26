"""Determinism: two runs over the same graph -> byte-identical outputs (AGENTS_04).

AGENTS_04 success criterion: "Re-running the same ruleset on the same graph is
deterministic (same outputs)." The engine achieves this by:
  - firing rules in (rule_id, rule_version) order,
  - iterating candidate nodes in ULID order,
  - never reading wall-clock or non-deterministic env inside a rule.

This test strips the ULIDs (which are time-prefixed by design) and compares the
deterministic payload of every adjustment/flag/audit event byte-for-byte.
"""

from __future__ import annotations

import json


def _normalise(payload: dict) -> dict:
    """Strip time-prefixed ULIDs so the deterministic shape is compared, not the ids."""
    stripped = json.loads(json.dumps(payload, sort_keys=True))
    for adj in stripped.get("adjustments", []):
        adj.pop("ulid", None)
    for flag in stripped.get("flags", []):
        flag.pop("ulid", None)
    for event in stripped.get("audit_events", []):
        event.pop("ulid", None)
        event.pop("output_refs", None)  # output_refs point at the stripped ULIDs
    return stripped


def _graph() -> dict:
    return {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000AA",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": 250_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 4,
                "extra": {"one_off": True},
            },
            {
                "ulid": "01J0LI0000000000000000BB",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "value": 10_000_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 5,
                "extra": {"related_party_amount": 2_500_000.0},
            },
        ],
        "edges": [],
    }


def test_two_runs_produce_identical_payloads(runner) -> None:
    deal_id = "01J0DEAL000000000000000010"
    first = runner.run(deal_id, _graph()).to_dict()
    second = runner.run(deal_id, _graph()).to_dict()

    assert _normalise(first) == _normalise(second)
    # And the byte-serialised form is identical too.
    assert json.dumps(_normalise(first), sort_keys=True) == json.dumps(
        _normalise(second), sort_keys=True
    )


def test_firing_order_is_stable_across_node_order(runner) -> None:
    """Reordering the input nodes must not change the output order."""
    graph = _graph()
    reversed_graph = {"nodes": list(reversed(graph["nodes"])), "edges": []}
    deal_id = "01J0DEAL000000000000000011"
    first = _normalise(runner.run(deal_id, graph).to_dict())
    second = _normalise(runner.run(deal_id, reversed_graph).to_dict())
    assert first == second
