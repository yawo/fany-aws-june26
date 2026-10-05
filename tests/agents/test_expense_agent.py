"""Expense normalisation specialist: one-off fixture -> add-back (AGENTS_06).

AGENTS_06 success criteria:
- Expense agent adds back a one-off expense with IFRS ref + confidence.
- Every adjustment/flag carries ``source_refs[]`` with verbatim quotes.
"""

from __future__ import annotations

from fany_agents.specialists import ExpenseNormalisationSpecialist

from tests.agents.conftest_agents06 import DOC_ULID, _li, _qualifies


def _one_off_fixture() -> dict:
    expense_ulid = "01J0LI0000000000000000EXP"
    footnote_ulid = "01J0FN0000000000000000EXF"
    return {
        "nodes": [
            _li(expense_ulid, "OtherOperatingExpense", 250_000.0, extra={"one_off": True}),
            {
                "ulid": footnote_ulid,
                "label": "Footnote",
                "name": "Restructuring charge",
                "source_document_ulid": DOC_ULID,
                "page": 6,
                "extra": {
                    "text": "Operating expenses include a EUR 250k one-off restructuring charge."
                },
            },
        ],
        "edges": [
            _qualifies(
                expense_ulid,
                footnote_ulid,
                "Operating expenses include a EUR 250k one-off restructuring charge.",
            )
        ],
    }


def _rule_one_off_adj() -> dict:
    return {
        "deal_id": "01J0DEAL000000000000000001",
        "line_item_ulid": "01J0LI0000000000000000EXP",
        "rule_id": "cfi.expense.add_back.one_off",
        "rule_version": "1.0.0",
        "delta_amount": -250_000.0,
        "rationale": "Non-recurring operating expense; add back to normalised EBITDA (IAS 1.99).",
        "confidence": 0.9,
        "ifrs_ref": "IAS 1.99",
        "source_refs": ["01J0LI0000000000000000EXP"],
        "impact_estimate": 250_000.0,
    }


def test_expense_agent_adds_back_one_off_with_ifrs_ref_and_confidence() -> None:
    agent = ExpenseNormalisationSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000001",
        graph_slice=_one_off_fixture(),
        rule_adjustments=[_rule_one_off_adj()],
        rule_flags=[],
    )
    assert result.status == "ok"
    adj = [a for a in result.adjustments if a.rule_id == "cfi.expense.add_back.one_off"]
    assert adj, "expected the one-off expense add-back"
    add_back = adj[0]
    assert add_back.delta_amount == -250_000.0
    assert add_back.ifrs_ref == "IAS 1.99"
    assert 0.0 < add_back.confidence <= 1.0
    assert add_back.source_refs
    # The footnote ULID is carried as a source_ref (evidence).
    assert "01J0FN0000000000000000EXF" in add_back.source_refs
    # Verbatim quote embedded in the rationale.
    assert "restructuring charge" in add_back.rationale.lower()


def test_expense_agent_flags_ifrs16_lease_mismatch() -> None:
    agent = ExpenseNormalisationSpecialist()
    graph = {
        "nodes": [
            _li("01J0LI0000000000000000ROU", "RightOfUseAssets", 5_000_000.0, statement_kind="bs"),
            # No matching lease liability -> off-balance-sheet exposure signal.
        ],
        "edges": [],
    }
    result = agent.run(
        deal_id="01J0DEAL000000000000000002",
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[],
    )
    flags = [f for f in result.flags if f.category == "lease_capitalisation_inconsistency"]
    assert flags, "expected an IFRS 16 lease capitalisation flag"
    flag = flags[0]
    assert flag.ifrs_ref == "IFRS 16"
    assert flag.recommended_verification
    assert flag.source_refs


def test_expense_agent_no_firing_on_clean_graph() -> None:
    agent = ExpenseNormalisationSpecialist()
    graph = {"nodes": [], "edges": []}
    result = agent.run(
        deal_id="01J0DEAL000000000000000003",
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.status == "ok"
    assert result.adjustments == []
    assert result.flags == []


def test_every_adjustment_carries_source_refs() -> None:
    agent = ExpenseNormalisationSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000004",
        graph_slice=_one_off_fixture(),
        rule_adjustments=[_rule_one_off_adj()],
        rule_flags=[],
    )
    assert result.adjustments
    for adj in result.adjustments:
        assert adj.source_refs, "adjustment has empty source_refs"
