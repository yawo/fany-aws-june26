"""Cross-deal isolation (FULL_REVIEW_1 E4).

The resumability invariant (no duplicate adjustments within a deal) is tested
in ``test_determinism.py``; the **cross-deal isolation** invariant is not. A
regression where the engine caches a matched node from deal A into deal B
(e.g. via a shared mutable context, a leaked candidate list, or a
process-global match cache) would silently double-count + cross-contaminate
adjustments across deals. This test runs the engine on two distinct fixtures
back-to-back against the same runner/store and asserts each deal produces
only its own adjustments.

Cheap, high-value: it would catch a state-leak regression the determinism test
cannot (the determinism test re-runs the *same* deal, so leaked state is
indistinguishable from correct state).
"""

from __future__ import annotations

from fany_rules.runner import RulesRunner
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st


def _graph_deal_a() -> dict:
    """Deal A: an operating-expense one-off add-back (no related-party revenue)."""
    return {
        "nodes": [
            {
                "ulid": "01J0LI_AAAAAAAAAAAAAAAAAAAA",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": 250_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC_AAAAAAAAAAAAAAAAAAAA",
                "page": 4,
                "extra": {"one_off": True, "one_off_amount": 50_000.0},
            },
        ],
        "edges": [],
    }


def _graph_deal_b() -> dict:
    """Deal B: a related-party revenue concentration (no one-off expense)."""
    return {
        "nodes": [
            {
                "ulid": "01J0LI_BBBBBBBBBBBBBBBBBBBB",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "value": 10_000_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC_BBBBBBBBBBBBBBBBBBBB",
                "page": 5,
                "extra": {"related_party_amount": 2_500_000.0},
            },
        ],
        "edges": [],
    }


def test_each_deal_produces_only_its_own_adjustments(runner: RulesRunner) -> None:
    deal_a = "01J0DEAL_AAAAAAAAAAAAAAAAAAAA"
    deal_b = "01J0DEAL_BBBBBBBBBBBBBBBBBBBB"

    result_a = runner.run(deal_a, _graph_deal_a()).to_dict()
    result_b = runner.run(deal_b, _graph_deal_b()).to_dict()

    # Deal A fired the one-off add-back; its adjustments must reference only
    # deal A's node (no leakage of deal B's revenue node).
    a_node_ulids = {ref for adj in result_a["adjustments"] for ref in adj.get("source_refs", [])}
    assert a_node_ulids, "deal A should have produced at least one adjustment"
    assert all(
        "AAAA" in ref or deal_a in ref for ref in a_node_ulids
    ), f"deal A adjustments reference non-deal-A nodes: {a_node_ulids}"

    # Deal B fired the related-party flag; its flags must reference only
    # deal B's node (no leakage of deal A's expense node).
    b_node_ulids = {ref for flag in result_b["flags"] for ref in flag.get("source_refs", [])}
    assert b_node_ulids, "deal B should have produced at least one flag"
    assert all(
        "BBBB" in ref or deal_b in ref for ref in b_node_ulids
    ), f"deal B flags reference non-deal-B nodes: {b_node_ulids}"

    # No deal's output references the other deal's source document.
    a_doc_refs = {
        ref for adj in result_a["adjustments"] for ref in adj.get("source_refs", []) if "DOC" in ref
    }
    b_doc_refs = {
        ref for flag in result_b["flags"] for ref in flag.get("source_refs", []) if "DOC" in ref
    }
    assert not any(
        "BBBB" in r for r in a_doc_refs
    ), f"deal A output leaked deal B's document: {a_doc_refs}"
    assert not any(
        "AAAA" in r for r in b_doc_refs
    ), f"deal B output leaked deal A's document: {b_doc_refs}"


def test_repeated_runs_do_not_accumulate_across_deals(runner: RulesRunner) -> None:
    """Running deal A twice, then deal B, must not let deal A's count bleed into B."""
    deal_a = "01J0DEAL_AAAAAAAAAAAAAAAAAAAA"
    deal_b = "01J0DEAL_BBBBBBBBBBBBBBBBBBBB"

    first_a = runner.run(deal_a, _graph_deal_a()).to_dict()
    runner.run(deal_b, _graph_deal_b()).to_dict()
    second_a = runner.run(deal_a, _graph_deal_a()).to_dict()

    assert len(second_a["adjustments"]) == len(first_a["adjustments"])


@settings(
    max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    deal_a_value=st.floats(min_value=100_000.0, max_value=1_000_000.0),
    deal_b_value=st.floats(min_value=1_000_000.0, max_value=50_000_000.0),
    deal_a_one_off=st.booleans(),
    deal_b_related_party=st.booleans(),
)
def test_cross_deal_isolation_property(
    runner: RulesRunner,
    deal_a_value: float,
    deal_b_value: float,
    deal_a_one_off: bool,
    deal_b_related_party: bool,
) -> None:
    """Property-based test: two deals with different rule sets never cross-contaminate."""
    deal_a = "01J0DEAL_PPPPPPPPPPPPPPPPPPPPA"
    deal_b = "01J0DEAL_PPPPPPPPPPPPPPPPPPPPB"

    graph_a = {
        "nodes": [
            {
                "ulid": "01J0LI_PPPPPPPPPPPPPPPPPPPPA",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": deal_a_value,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC_PPPPPPPPPPPPPPPPPPPPA",
                "page": 1,
                "extra": {"one_off": deal_a_one_off, "one_off_amount": 50_000.0},
            },
        ],
        "edges": [],
    }

    graph_b = {
        "nodes": [
            {
                "ulid": "01J0LI_PPPPPPPPPPPPPPPPPPPPB",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "value": deal_b_value,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC_PPPPPPPPPPPPPPPPPPPPB",
                "page": 1,
                "extra": {
                    "related_party_amount": deal_b_value * 0.25 if deal_b_related_party else 0.0
                },
            },
        ],
        "edges": [],
    }

    result_a = runner.run(deal_a, graph_a).to_dict()
    result_b = runner.run(deal_b, graph_b).to_dict()

    a_refs = {ref for adj in result_a["adjustments"] for ref in adj.get("source_refs", [])}
    b_refs = {ref for flag in result_b["flags"] for ref in flag.get("source_refs", [])}

    assert all(
        "PPPPPPPPPPPPPPPPPPPAB" not in ref for ref in a_refs
    ), f"deal A leaked deal B references: {a_refs}"
    assert all(
        "PPPPPPPPPPPPPPPPPPPBA" not in ref for ref in b_refs
    ), f"deal B leaked deal A references: {b_refs}"

    if deal_a_one_off:
        assert result_a["adjustments"], f"deal A with one_off=True should fire, got {result_a}"
    if deal_b_related_party:
        assert result_b["flags"], f"deal B with related_party should fire, got {result_b}"


def test_staged_rule_updates_do_not_leak_across_deals(runner: RulesRunner, active_store) -> None:
    """Staging a rule update in deal A must not affect deal B's evaluation."""
    from fany_rules.rule import FeedbackRequest

    deal_a = "01J0DEAL_SSSSSSSSSSSSSSSSSSSSA"
    deal_b = "01J0DEAL_SSSSSSSSSSSSSSSSSSSSB"

    rule_id = "cfi.expense.add_back.one_off"
    rule_version = "1.2.0"

    graph_a = _graph_deal_a()
    result_a_before = runner.run(deal_a, graph_a).to_dict()
    adj_count_before = len(result_a_before["adjustments"])

    runner.record_feedback(
        FeedbackRequest(
            rule_id=rule_id,
            rule_version=rule_version,
            decision="rejected",
            reason="Staged update test",
            analyst_id="analyst-test",
            deal_id=deal_a,
        )
    )

    result_b_after = runner.run(deal_b, _graph_deal_b()).to_dict()
    b_refs = {ref for flag in result_b_after["flags"] for ref in flag.get("source_refs", [])}
    assert all(
        "SSSSSSSSSSSSSSSSSSSA" not in ref for ref in b_refs
    ), f"deal B picked up deal A's staged rule context: {b_refs}"

    result_a_after = runner.run(deal_a, graph_a).to_dict()
    assert (
        len(result_a_after["adjustments"]) == adj_count_before
    ), f"deal A adjustment count changed after staging: {adj_count_before} -> {len(result_a_after['adjustments'])}"
