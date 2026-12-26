"""DD Milestone 9: LBO review wraps the existing engine (models service)."""

from __future__ import annotations

import io
import json

from fany_models.excel_export import export_lbo
from fany_models.lbo import LBOModel
from fany_models.lbo_review import integrity_checks, review_lbo
from openpyxl import load_workbook

INPUTS = {
    "case": "lender",
    "currency": "EUR",
    "target_irr_hurdle": 0.10,
    "entry_multiple": 8.0,
    "inputs": [
        {
            "name": name,
            "value": value,
            "currency": "EUR",
            "case": "lender",
            "source_kind": "document",
            "finding_id": f"finding-{name}",
            "source_refs": [{"kind": "document", "document_id": "doc-1", "page": 2}],
        }
        for name, value in (("net_debt", 1_000_000.0), ("nwc", 300_000.0), ("capex", 600_000.0))
    ],
}


def test_review_reuses_engine_unchanged(adjusted_financials) -> None:
    result, assessment = review_lbo(
        adjusted_financials, run_id="r1", model_inputs=INPUTS, reliability_gate="high"
    )
    direct = LBOModel(entry_multiple=8.0).run(adjusted_financials, run_id="r1")
    assert result.irr == direct.irr and result.moic == direct.moic
    assert assessment.status == "complete"
    assert assessment.missing_inputs == []
    assert assessment.hurdle_met is (result.irr >= 0.10)
    assert all(c.status == "pass" for c in assessment.integrity_checks)
    drivers = {(s.driver, round(s.driver_value, 4)) for s in assessment.sensitivities}
    assert ("entry_multiple", 7.0) in drivers and ("entry_multiple", 9.0) in drivers
    # Reproducible: same inputs, same sensitivities.
    _, again = review_lbo(
        adjusted_financials, run_id="r1", model_inputs=INPUTS, reliability_gate="high"
    )
    assert again.sensitivities == assessment.sensitivities


def test_missing_inputs_and_defaults_labelled(adjusted_financials) -> None:
    _, assessment = review_lbo(adjusted_financials, run_id="r1", model_inputs={"currency": "EUR"})
    assert "net_debt" in assessment.missing_inputs
    assert "target_irr_hurdle" in assessment.missing_inputs
    assert assessment.hurdle_met is None
    assert assessment.conditional is True
    defaults = [
        i for i in assessment.inputs if i.assumption_label and "default" in i.assumption_label
    ]
    assert defaults  # engine defaults are explicit assumptions, not silent


def test_integrity_checks_detect_broken_fixture(adjusted_financials) -> None:
    result = LBOModel(entry_multiple=8.0).run(adjusted_financials, run_id="r1")
    result.scenarios[0].sources_uses.uses["purchase_of_equity"] += 5_000_000.0
    result.scenarios[0].debt_schedule[0].closing_balance = -1.0
    checks = {
        c.check_id: c.status
        for c in integrity_checks(result, ebitda=2_000_000.0, entry_multiple=8.0)
    }
    assert checks["sources_equals_uses:base"] == "fail"
    assert checks["nonnegative_debt:base"] == "fail"


def test_provenance_round_trips_json_and_excel(adjusted_financials) -> None:
    result, assessment = review_lbo(
        adjusted_financials, run_id="r1", model_inputs=INPUTS, reliability_gate="high"
    )
    payload = json.loads(assessment.model_dump_json())
    net_debt = next(i for i in payload["inputs"] if i["name"] == "net_debt")
    assert net_debt["finding_id"] == "finding-net_debt"
    assert net_debt["case"] == "lender"

    wb = load_workbook(io.BytesIO(export_lbo(result, provenance=assessment.inputs)))
    assert "Provenance" in wb.sheetnames
    rows = list(wb["Provenance"].iter_rows(values_only=True))
    assert any(row[0] == "net_debt" and row[6] == "finding-net_debt" for row in rows)
    # Legacy export without provenance is unchanged in shape.
    legacy = load_workbook(io.BytesIO(export_lbo(result)))
    assert "Provenance" not in legacy.sheetnames
