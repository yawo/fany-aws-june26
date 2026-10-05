"""Bridge invariant + period model (REVIEW_OPUS_OCT C1/C2/M4, M-Real gate #1).

* Reported EBITDA is one period's figure: an explicit EBITDA line, else
  EBIT + |D&A| — never several years or documents summed, never EBIT alone.
* ``adjusted.ebitda == reported.ebitda + Σ delta`` over the in-scope
  adjustments, and the output bridge walks exactly that.
* Sign convention: expenses negative, so an add-back (``-value``) is positive
  and moves the line item and EBITDA by the same amount.
"""

from __future__ import annotations

from typing import Any

import pytest
from fany_config import AdjustedFinancials, AdjustmentLine
from fany_config.financials import (
    bridge_adjustments,
    headline_period,
    reported_ebitda,
    signed_value,
    summarise,
)

DOC17, DOC18 = "01J0DOC2017000000000000001", "01J0DOC2018000000000000001"


def _li(ulid: str, canonical: str | None, value: float, period: str, **kw: Any) -> dict[str, Any]:
    kind = kw.pop("statement_kind", "pl")
    return {
        "ulid": ulid,
        "label": "LineItem",
        "canonical_ifrs": canonical,
        "value": signed_value(canonical, value),
        "period": period,
        "statement_kind": kind,
        "source_document_ulid": DOC18 if period == "2018" else DOC17,
        **kw,
    }


def _adj(line: str, delta: float) -> AdjustmentLine:
    return AdjustmentLine(
        deal_id="D", line_item_ulid=line, delta_amount=delta, rationale="r", confidence=0.9
    )


ITEMS = [
    _li("REV17", "Revenue", 1_750.3, "2017"),
    _li("EBIT17", "OperatingProfitOrLoss", 320.3, "2017"),
    _li("DA17", "DepreciationAndAmortisation", 220.0, "2017"),
    _li("REV18", "Revenue", 2_000.0, "2018"),
    _li("OPEX18", "OtherOperatingExpense", 200.0, "2018"),
    _li("RESTR18", "RestructuringExpense", 50.0, "2018"),
    _li("EBIT18", "OperatingProfitOrLoss", 420.0, "2018"),
    _li("DA18", "DepreciationAndAmortisation", 240.0, "2018"),
    _li("TAX18", "IncomeTaxExpense", 100.0, "2018"),
    _li("GW18", "Goodwill", 1_100.0, "2018", statement_kind="bs"),
]


def test_reported_ebitda_is_the_latest_period_ebit_plus_da() -> None:
    assert headline_period(ITEMS) == "2018"
    assert reported_ebitda(ITEMS, "2018") == 660.0  # 420 + 240, not 770.3 or 1,400
    assert reported_ebitda(ITEMS, "2017") == pytest.approx(540.3)


def test_explicit_ebitda_line_wins_and_ebit_is_never_passed_off_as_ebitda() -> None:
    with_line = [*ITEMS, _li("EBITDA18", "EBITDA", 655.0, "2018")]
    assert reported_ebitda(with_line, "2018") == 655.0  # not 655 + 420
    no_da = [i for i in ITEMS if i["ulid"] != "DA18"]
    assert reported_ebitda(no_da, "2018") is None


def test_cash_flow_depreciation_is_the_fallback_for_da() -> None:
    items = [i for i in ITEMS if i["ulid"] != "DA18"]
    items.append(
        _li("CFDA18", "DepreciationCashFlowAdjustment", 239.0, "2018", statement_kind="cf")
    )
    assert reported_ebitda(items, "2018") == 659.0


def test_expenses_are_negative_and_add_backs_positive() -> None:
    restructuring = next(i for i in ITEMS if i["ulid"] == "RESTR18")
    assert restructuring["value"] == -50.0
    assert signed_value("Revenue", 10.0) == 10.0
    assert signed_value("CapitalExpenditure", 90.0) == -90.0


@pytest.mark.parametrize(
    ("adjustments", "expected_delta"),
    [
        ([_adj("RESTR18", 50.0)], 50.0),  # add-back raises EBITDA
        ([_adj("REV18", -500.0), _adj("RESTR18", 50.0)], -450.0),
        ([_adj("REV17", -400.0)], 0.0),  # prior period: out of the headline bridge
        ([_adj("GW18", -100.0)], 0.0),  # balance sheet: out of scope
        ([_adj("DA18", 240.0), _adj("TAX18", 100.0)], 0.0),  # below EBITDA
        ([_adj("UNKNOWN", 999.0)], 0.0),  # dangling target
    ],
)
def test_adjusted_equals_reported_plus_in_scope_deltas(
    adjustments: list[AdjustmentLine], expected_delta: float
) -> None:
    reported, adjusted = summarise(ITEMS, adjustments)
    scoped = bridge_adjustments(ITEMS, adjustments, reported["period"])
    assert adjusted["ebitda"] == reported["ebitda"] + sum(a.delta_amount for a in scoped)
    assert adjusted["ebitda"] - reported["ebitda"] == pytest.approx(expected_delta)


def _contract(adjustments: list[AdjustmentLine]) -> AdjustedFinancials:
    from fany_config import ReportedFinancials

    reported, adjusted = summarise(ITEMS, adjustments)
    return AdjustedFinancials(
        deal_id="D",
        run_id="R",
        reported=ReportedFinancials(deal_id="D", **reported),
        adjusted=ReportedFinancials(deal_id="D", **adjusted),
        adjustments=adjustments,
        confidence=0.8,
    )


def test_output_bridge_walk_closes_on_adjusted_ebitda() -> None:
    from fany_output.pack_service import OutputPackService

    af = _contract([_adj("REV18", -500.0), _adj("RESTR18", 50.0), _adj("GW18", -100.0)])
    service = OutputPackService.__new__(OutputPackService)
    service._materiality_threshold = 0.05
    bridge = service._build_bridge(af)
    assert bridge.steps[0].running == af.reported.ebitda == 660.0
    assert bridge.steps[-1].running == af.adjusted.ebitda == 210.0
    assert bridge.adjusted_ebitda == bridge.reported_ebitda + sum(
        s.delta for s in bridge.steps if not (s.is_reported or s.is_adjusted)
    )
    # The balance-sheet adjustment is logged, not walked.
    assert len(bridge.steps) == 4


def test_router_does_not_double_count_a_rule_add_back_a_specialist_re_emits(
    runner, registry
) -> None:
    from tests.agents.conftest import StubSpecialist

    rule_adj = {
        "line_item_ulid": "RESTR18",
        "delta_amount": 50.0,
        "rationale": "Restructuring charge is non-recurring",
        "confidence": 0.85,
        "rule_id": "cfi.expense.add_back.restructuring",
        "rule_version": "1.1.0",
    }

    class Echo(StubSpecialist):
        def run(self, **kwargs: Any) -> Any:
            result = super().run(**kwargs)
            from fany_agents.protocol import Adjustment

            result.adjustments = [Adjustment(**{**rule_adj, "rationale": "with evidence"})]
            return result

    registry.register(Echo("expense", confidence=0.8))
    state = runner.start_run(
        "D", graph_slice={"nodes": ITEMS, "edges": []}, rule_adjustments=[rule_adj], rule_flags=[]
    )
    af = AdjustedFinancials.model_validate(state.adjusted_financials)
    assert [a.agent_name for a in af.adjustments] == ["expense"]
    assert af.adjusted.ebitda == af.reported.ebitda + 50.0
