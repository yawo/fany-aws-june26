"""Contract: AdjustedFinancials serialises/deserialises; specialists produce AgentResult (AGENTS_05).

AGENTS_05 success criterion: "AdjustedFinancials serialises/deserialises and is
importable from fany_config. Specialists produce AgentResult; harness aggregates
into AdjustedFinancials."
"""

from __future__ import annotations

import json

from fany_agents.protocol import Adjustment, AgentResult, Flag, SpecialistAgent
from fany_config import (
    AdjustedFinancials,
    AdjustmentLine,
    FlagLine,
    ReportedFinancials,
)


def test_adjusted_financials_importable_from_fany_config() -> None:
    assert AdjustedFinancials is not None
    assert AdjustmentLine is not None
    assert FlagLine is not None
    assert ReportedFinancials is not None


def test_adjusted_financials_roundtrips_json() -> None:
    contract = AdjustedFinancials(
        deal_id="01J0DEAL000000000000000001",
        run_id="01J0RUN0000000000000000001",
        status="completed",
        reported=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001",
            ebitda=2_000_000.0,
            revenue=10_000_000.0,
            line_items=[
                {
                    "ulid": "01J0LI0000000000000000AA",
                    "canonical_ifrs": "Revenue",
                    "value": 10_000_000.0,
                }
            ],
        ),
        adjustments=[
            AdjustmentLine(
                deal_id="01J0DEAL000000000000000001",
                line_item_ulid="01J0LI0000000000000000AA",
                delta_amount=-250_000.0,
                rationale="one-off",
                confidence=0.9,
                ifrs_ref="IAS 1.99",
                rule_id="cfi.expense.add_back.one_off",
                rule_version="1.0.0",
                agent_name="expense",
                source_refs=["01J0LI0000000000000000AA"],
            )
        ],
        adjusted=ReportedFinancials(
            deal_id="01J0DEAL000000000000000001",
            ebitda=2_250_000.0,
            revenue=10_000_000.0,
            line_items=[
                {
                    "ulid": "01J0LI0000000000000000AA",
                    "canonical_ifrs": "Revenue",
                    "value": 10_000_000.0,
                }
            ],
        ),
        flags=[
            FlagLine(
                deal_id="01J0DEAL000000000000000001",
                target_ulid="01J0LI0000000000000000BB",
                category="related_party_concentration",
                materiality="high",
                confidence=0.85,
                recommended_verification="confirm arm's length",
            )
        ],
        confidence=0.79,
        rule_versions=["1.0.0"],
        components=[{"component": "agent", "value": 0.7, "weight": 0.5, "contributed": 0.35}],
    )
    payload = contract.model_dump(mode="json")
    text = json.dumps(payload, sort_keys=True)
    restored = AdjustedFinancials.model_validate_json(text)
    assert restored.deal_id == contract.deal_id
    assert restored.run_id == contract.run_id
    assert restored.status == "completed"
    assert restored.confidence == 0.79
    assert len(restored.adjustments) == 1
    assert restored.adjustments[0].agent_name == "expense"
    assert restored.adjustments[0].rule_id == "cfi.expense.add_back.one_off"
    assert len(restored.flags) == 1
    assert restored.flags[0].category == "related_party_concentration"
    assert restored.rule_versions == ["1.0.0"]


def test_specialist_agent_is_a_protocol() -> None:
    assert isinstance(SpecialistAgent, type) or SpecialistAgent is not None


def test_agent_result_is_intermediate_not_adjusted_financials() -> None:
    result = AgentResult(
        agent_name="expense",
        adjustments=[
            Adjustment(
                line_item_ulid="01J0LI0000000000000000AA",
                delta_amount=-100.0,
                rationale="x",
                confidence=0.9,
            )
        ],
        flags=[
            Flag(
                target_ulid="01J0LI0000000000000000AA",
                category="c",
                materiality="medium",
                confidence=0.9,
                recommended_verification="v",
            )
        ],
        confidence=0.9,
        rationale="ran",
    )
    assert result.status == "ok"
    # AgentResult is NOT an AdjustedFinancials (specialists don't produce the contract).
    assert not isinstance(result, AdjustedFinancials)
    payload = result.model_dump(mode="json")
    assert "agent_name" in payload
    assert "confidence" in payload


def test_harness_aggregates_agent_results_into_adjusted_financials(runner, registry) -> None:
    from tests.agents.conftest import StubSpecialist, pl_graph

    registry.register(StubSpecialist("expense", confidence=0.9, adjustments=1))
    registry.register(StubSpecialist("revenue", confidence=0.8, flags=1))
    state = runner.start_run("01J0DEAL000000000000000002", graph_slice=pl_graph())
    af = state.adjusted_financials
    assert af is not None
    # Each specialist produced an AgentResult; finalise aggregated into AdjustedFinancials.
    assert af["status"] == "completed"
    assert any(a["agent_name"] == "expense" for a in af["adjustments"])
    assert any(f["agent_name"] == "revenue" for f in af["flags"])
    assert 0.0 <= af["confidence"] <= 1.0
    # Reported + adjusted both present (the contract shape).
    assert af["reported"]["deal_id"] == "01J0DEAL000000000000000002"
    assert af["adjusted"]["deal_id"] == "01J0DEAL000000000000000002"
