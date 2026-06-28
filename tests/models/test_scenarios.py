"""Scenarios: base/upside/downside differ; each has a narrative (AGENTS_07)."""

from __future__ import annotations

from fany_models.assumptions import ScenarioName


def test_dcf_three_scenarios_differ_and_each_has_narrative(dcf_model, adjusted_financials) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1")
    by_name = {s.scenario: s for s in result.scenarios}
    assert set(by_name) == {ScenarioName.BASE, ScenarioName.UPSIDE, ScenarioName.DOWNSIDE}
    # Upside growth > base > downside.
    assert by_name[ScenarioName.UPSIDE].growth > by_name[ScenarioName.BASE].growth
    assert by_name[ScenarioName.BASE].growth > by_name[ScenarioName.DOWNSIDE].growth
    # Equity value moves in the same direction as growth.
    assert by_name[ScenarioName.UPSIDE].equity_value > by_name[ScenarioName.BASE].equity_value
    assert by_name[ScenarioName.BASE].equity_value > by_name[ScenarioName.DOWNSIDE].equity_value
    for s in result.scenarios:
        assert s.narrative, f"scenario {s.scenario} missing narrative"
        # Narrative names the single driving assumption (growth).
        assert "growth" in s.narrative.lower()


def test_lbo_three_scenarios_each_has_narrative(lbo_model, adjusted_financials) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r1")
    assert len(result.scenarios) == 3
    for s in result.scenarios:
        assert s.narrative
        # LBO narratives name the exit multiple as the single driving assumption.
        assert "multiple" in s.narrative.lower()
