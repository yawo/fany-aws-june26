"""Routing integration with AGENTS_05 (AGENTS_06).

AGENTS_06 success criterion: full run dispatches to all five specialists; each
produces an ``AgentResult``; AGENTS_05 aggregates into ``AdjustedFinancials``
per the contract in ``packages/fany-config``.

Uses the default registry (all five specialists registered) so the run
exercises the real specialists rather than stubs. A Wirecard-style fixture
deal drives at least one adjustment or flag from each specialist.
"""

from __future__ import annotations

from fany_agents.harness import AgentsRunner, CapturingAuditBus
from fany_agents.harness.checkpointer import build_sqlite_checkpointer
from fany_agents.router import InMemorySpecialistRegistry
from fany_agents.specialists import default_registry
from fany_config import AdjustedFinancials

from tests.agents.conftest_agents06 import DOC_ULID, _li, _qualifies


def _wirecard_fixture() -> dict:
    revenue_ulid = "01J0LI0000000000000000REV"
    expense_ulid = "01J0LI0000000000000000EXP"
    receivables_ulid = "01J0LI0000000000000000REC"
    goodwill_ulid = "01J0LI0000000000000000GW"
    statement_ulid = "01J0MS0000000000000000001"
    footnote_ulid = "01J0FN0000000000000000FN"
    disclosure_ulid = "01J0DS0000000000000000OB"
    return {
        "nodes": [
            _li(
                revenue_ulid,
                "Revenue",
                10_000_000.0,
                extra={"related_party_amount": 2_500_000.0, "prior_value": 8_000_000.0},
            ),
            _li(
                "01J0LI000000000000000CFA",
                "CashFlowFromOperatingActivities",
                2_000_000.0,
                statement_kind="cf",
                extra={"prior_value": 2_500_000.0},
            ),
            _li(expense_ulid, "OtherOperatingExpense", 250_000.0, extra={"one_off": True}),
            _li(
                receivables_ulid,
                "TradeReceivables",
                4_000_000.0,
                statement_kind="bs",
                extra={"prior_value": 1_200_000.0},
            ),
            _li(goodwill_ulid, "Goodwill", 6_000_000.0, statement_kind="bs"),
            _li(
                "01J0LI0000000000000000EQ",
                "EquityAttributableToShareholders",
                10_000_000.0,
                statement_kind="bs",
            ),
            {
                "ulid": statement_ulid,
                "label": "ManagementStatement",
                "name": "Revenue grew 30%",
                "source_document_ulid": DOC_ULID,
                "page": 2,
                "extra": {"text": "We grew revenue 30% year on year driven by merchant acquiring."},
            },
            {
                "ulid": footnote_ulid,
                "label": "Footnote",
                "name": "Related-party note",
                "source_document_ulid": DOC_ULID,
                "page": 5,
                "extra": {
                    "text": "Revenue comprises EUR 2.5m from related parties in merchant acquiring."
                },
            },
            {
                "ulid": disclosure_ulid,
                "label": "Disclosure",
                "name": "Off-balance-sheet exposure",
                "source_document_ulid": DOC_ULID,
                "page": 9,
                "extra": {"text": "Undisclosed third-party acquirer contingent liability."},
            },
        ],
        "edges": [
            _qualifies(
                revenue_ulid,
                footnote_ulid,
                "Revenue comprises EUR 2.5m from related parties in merchant acquiring.",
            ),
            _qualifies(
                revenue_ulid,
                statement_ulid,
                "We grew revenue 30% year on year driven by merchant acquiring.",
            ),
        ],
    }


def _rule_outputs() -> tuple[list[dict], list[dict]]:
    adjustments = [
        {
            "deal_id": "01J0DEAL000000000000000001",
            "line_item_ulid": "01J0LI0000000000000000EXP",
            "rule_id": "cfi.expense.add_back.one_off",
            "rule_version": "1.0.0",
            "delta_amount": -250_000.0,
            "rationale": "one-off",
            "confidence": 0.9,
            "ifrs_ref": "IAS 1.99",
            "source_refs": ["01J0LI0000000000000000EXP"],
            "impact_estimate": 250_000.0,
        }
    ]
    flags = [
        {
            "deal_id": "01J0DEAL000000000000000001",
            "target_ulid": "01J0LI0000000000000000REV",
            "rule_id": "cfi.revenue.related_party_concentration",
            "rule_version": "1.0.0",
            "category": "related_party_concentration",
            "materiality": "high",
            "confidence": 0.85,
            "recommended_verification": "verify",
            "ifrs_ref": "IAS 24",
            "source_refs": ["01J0LI0000000000000000REV"],
        },
        {
            "deal_id": "01J0DEAL000000000000000001",
            "target_ulid": "01J0LI0000000000000000GW",
            "rule_id": "cfi.balance_sheet.goodwill_impairment_signal",
            "rule_version": "1.0.0",
            "category": "goodwill_impairment_risk",
            "materiality": "high",
            "confidence": 0.8,
            "recommended_verification": "verify",
            "ifrs_ref": "IAS 36",
            "source_refs": ["01J0LI0000000000000000GW"],
        },
        {
            "deal_id": "01J0DEAL000000000000000001",
            "target_ulid": "01J0LI0000000000000000REC",
            "rule_id": "cfi.working_capital.dso_deterioration",
            "rule_version": "1.0.0",
            "category": "dso_deterioration",
            "materiality": "high",
            "confidence": 0.75,
            "recommended_verification": "verify",
            "ifrs_ref": "IFRS 15",
            "source_refs": ["01J0LI0000000000000000REC"],
        },
        {
            "deal_id": "01J0DEAL000000000000000001",
            "target_ulid": "01J0LI0000000000000000AF",
            "rule_id": "cfi.management.auditor_change",
            "rule_version": "1.0.0",
            "category": "auditor_change",
            "materiality": "high",
            "confidence": 0.9,
            "recommended_verification": "verify",
            "ifrs_ref": "ISA 560",
            "source_refs": ["01J0LI0000000000000000AF"],
        },
    ]
    return adjustments, flags


def _runner() -> AgentsRunner:
    registry: InMemorySpecialistRegistry = default_registry()
    bus = CapturingAuditBus()
    return AgentsRunner(
        registry=registry,
        audit_bus=bus,
        checkpointer=build_sqlite_checkpointer(path=":memory:"),
    )


def test_full_run_dispatches_to_all_five_specialists() -> None:
    runner = _runner()
    adjustments, flags = _rule_outputs()
    state = runner.start_run(
        "01J0DEAL000000000000000001",
        graph_slice=_wirecard_fixture(),
        rule_adjustments=adjustments,
        rule_flags=flags,
    )
    assert state.status == "completed"
    assert set(state.dispatched) == {
        "revenue",
        "expense",
        "working_capital",
        "balance_sheet",
        "management",
    }
    af = state.adjusted_financials
    assert af is not None
    # AGENTS_05 aggregates into a valid AdjustedFinancials contract.
    contract = AdjustedFinancials.model_validate(af)
    assert contract.deal_id == "01J0DEAL000000000000000001"
    assert contract.adjustments or contract.flags
    assert 0.0 <= contract.confidence <= 1.0


def test_each_specialist_produces_at_least_one_output() -> None:
    runner = _runner()
    adjustments, flags = _rule_outputs()
    state = runner.start_run(
        "01J0DEAL000000000000000002",
        graph_slice=_wirecard_fixture(),
        rule_adjustments=adjustments,
        rule_flags=flags,
    )
    af = state.adjusted_financials
    assert af is not None
    agent_adjustments = {a["agent_name"] for a in af["adjustments"] if a.get("agent_name")}
    agent_flags = {f["agent_name"] for f in af["flags"] if f.get("agent_name")}
    producing = agent_adjustments | agent_flags
    # Each specialist must produce >=1 adjustment or flag on the fixture deal.
    for specialist in ("revenue", "expense", "working_capital", "balance_sheet", "management"):
        assert specialist in producing, f"{specialist} produced no adjustment/flag"


def test_aggregated_financials_carries_source_refs() -> None:
    runner = _runner()
    adjustments, flags = _rule_outputs()
    state = runner.start_run(
        "01J0DEAL000000000000000003",
        graph_slice=_wirecard_fixture(),
        rule_adjustments=adjustments,
        rule_flags=flags,
    )
    af = state.adjusted_financials
    assert af is not None
    for adj in af["adjustments"]:
        if adj.get("agent_name"):
            assert adj.get("source_refs"), "specialist adjustment missing source_refs"
    for flag in af["flags"]:
        if flag.get("agent_name"):
            assert flag.get("source_refs"), "specialist flag missing source_refs"


def test_adjusted_financials_reflects_revenue_add_back() -> None:
    runner = _runner()
    adjustments, flags = _rule_outputs()
    state = runner.start_run(
        "01J0DEAL000000000000000004",
        graph_slice=_wirecard_fixture(),
        rule_adjustments=adjustments,
        rule_flags=flags,
    )
    af = state.adjusted_financials
    assert af is not None
    # Reported revenue 10m; the revenue specialist adds back -2.5m related party.
    revenue_adj = [
        a
        for a in af["adjustments"]
        if a.get("agent_name") == "revenue"
        and a.get("line_item_ulid") == "01J0LI0000000000000000REV"
    ]
    assert revenue_adj
    assert any(a["delta_amount"] == -2_500_000.0 for a in revenue_adj)
