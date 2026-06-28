"""Working capital specialist: DSO trend + factoring fixtures -> flags (AGENTS_06).

AGENTS_06 success criteria:
- Working-capital agent computes DSO trend and flags a sharp deterioration.
- Factoring disclosure -> flag.
- Every adjustment/flag carries ``source_refs[]``.
"""

from __future__ import annotations

from fany_agents.specialists import WorkingCapitalSpecialist

from tests.agents.conftest_agents06 import DOC_ULID, _li


def _dso_deterioration_fixture() -> dict:
    receivables_ulid = "01J0LI0000000000000000REC"
    return {
        "nodes": [
            _li(
                receivables_ulid,
                "TradeReceivables",
                # Current: 90 days DSO; prior: 50 days -> sharp deterioration.
                4_000_000.0,
                statement_kind="bs",
                extra={"prior_value": 1_200_000.0},
            ),
            _li(
                "01J0LI0000000000000000REV",
                "Revenue",
                16_000_000.0,
                extra={"prior_value": 8_000_000.0},
            ),
        ],
        "edges": [],
    }


def _factoring_fixture() -> dict:
    receivables_ulid = "01J0LI0000000000000000REC"
    disclosure_ulid = "01J0DS0000000000000000001"
    return {
        "nodes": [
            _li(
                receivables_ulid,
                "TradeReceivables",
                4_000_000.0,
                statement_kind="bs",
                extra={"factored": True, "factoring_recourse": "without"},
            ),
            {
                "ulid": disclosure_ulid,
                "label": "Disclosure",
                "name": "Factoring arrangement",
                "source_document_ulid": DOC_ULID,
                "page": 7,
                "extra": {"text": "Trade receivables of EUR 4.0m are factored without recourse."},
            },
        ],
        "edges": [],
    }


def test_working_capital_computes_dso_trend_and_flags_deterioration() -> None:
    agent = WorkingCapitalSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000001",
        graph_slice=_dso_deterioration_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.status == "ok"
    flags = [f for f in result.flags if f.category == "dso_deterioration"]
    assert flags, "expected a DSO deterioration flag"
    flag = flags[0]
    assert flag.ifrs_ref == "IFRS 15"
    assert flag.recommended_verification
    assert "days" in flag.recommended_verification
    assert flag.source_refs
    assert "01J0LI0000000000000000REC" in flag.source_refs


def test_working_capital_flags_factoring_disclosure() -> None:
    agent = WorkingCapitalSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000002",
        graph_slice=_factoring_fixture(),
        rule_adjustments=[],
        rule_flags=[],
    )
    flags = [f for f in result.flags if f.category == "factoring"]
    assert flags, "expected a factoring flag"
    flag = flags[0]
    assert flag.ifrs_ref == "IFRS 9"
    assert "without recourse" in flag.recommended_verification
    assert flag.source_refs


def test_working_capital_aggregates_rule_dso_flag_with_metric() -> None:
    agent = WorkingCapitalSpecialist()
    graph = _dso_deterioration_fixture()
    rule_flag = {
        "deal_id": "01J0DEAL000000000000000003",
        "target_ulid": "01J0LI0000000000000000REC",
        "rule_id": "cfi.working_capital.dso_deterioration",
        "rule_version": "1.0.0",
        "category": "dso_deterioration",
        "materiality": "high",
        "confidence": 0.75,
        "recommended_verification": "compute DSO trend",
        "ifrs_ref": "IFRS 15",
        "source_refs": ["01J0LI0000000000000000REC"],
    }
    result = agent.run(
        deal_id="01J0DEAL000000000000000003",
        graph_slice=graph,
        rule_adjustments=[],
        rule_flags=[rule_flag],
    )
    rule_flags = [f for f in result.flags if f.rule_id == "cfi.working_capital.dso_deterioration"]
    assert rule_flags
    assert "days" in rule_flags[0].recommended_verification


def test_working_capital_no_firing_on_clean_graph() -> None:
    agent = WorkingCapitalSpecialist()
    result = agent.run(
        deal_id="01J0DEAL000000000000000004",
        graph_slice={"nodes": [], "edges": []},
        rule_adjustments=[],
        rule_flags=[],
    )
    assert result.status == "ok"
    assert result.flags == []
    assert result.adjustments == []
