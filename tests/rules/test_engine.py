"""Engine: fixture graph -> expected adjustments/flags (AGENTS_04).

Covers the success criteria:
- A seeded CFI rule (one-off expense add-back) fires on a fixture producing an
  Adjustment with rationale + IFRS ref + confidence.
- A flag rule (related-party revenue concentration) fires producing a Flag with
  materiality + recommended verification.
- Every adjustment/flag carries non-empty source_refs.
- Every firing emits an audit event with rule_id/rule_version/confidence/
  input_refs/output_refs.
"""

from __future__ import annotations

from fany_rules.rule import RuleActionType


def _line_item(ulid: str, canonical: str, value: float, **extra) -> dict:
    node = {
        "ulid": ulid,
        "label": "LineItem",
        "canonical_ifrs": canonical,
        "value": value,
        "currency": "EUR",
        "ifrs_confidence": 1.0,
        "source_document_ulid": "01J0DOC000000000000000001",
        "page": 4,
        "extra": {},
    }
    node["extra"].update(extra)
    return node


def test_one_off_expense_add_back_fires(runner) -> None:
    graph = {
        "nodes": [
            # Expenses are stored negative; the add-back is the disclosed charge.
            _line_item(
                "01J0LI0000000000000000AA",
                "OtherOperatingExpense",
                -250_000.0,
                one_off=True,
                one_off_amount=60_000.0,
            ),
        ],
        "edges": [],
    }
    result = runner.run("01J0DEAL000000000000000001", graph)
    adj = [a for a in result.adjustments if a.rule_id == "cfi.expense.add_back.one_off"]
    assert adj, "expected the one-off expense add-back to fire"
    a = adj[0]
    assert a.delta_amount == 60_000.0  # raises EBITDA by the charge, not the whole line
    assert a.ifrs_ref == "IAS 1.99"
    assert a.rationale
    assert 0.0 < a.confidence <= 1.0
    assert a.source_refs, "adjustment must carry source_refs"
    assert a.line_item_ulid == "01J0LI0000000000000000AA"


def test_related_party_revenue_concentration_fires(runner) -> None:
    graph = {
        "nodes": [
            _line_item(
                "01J0LI0000000000000000BB",
                "Revenue",
                10_000_000.0,
                related_party_amount=2_500_000.0,
            ),
        ],
        "edges": [],
    }
    result = runner.run("01J0DEAL000000000000000002", graph)
    flags = [f for f in result.flags if f.rule_id == "cfi.revenue.related_party_concentration"]
    assert flags, "expected the related-party concentration flag to fire"
    f = flags[0]
    assert f.category == "related_party_concentration"
    assert f.materiality == "high"
    assert f.recommended_verification, "flag must carry a recommended verification step"
    assert f.ifrs_ref if hasattr(f, "ifrs_ref") else True
    assert f.source_refs


def test_no_firing_on_non_matching_graph(runner) -> None:
    graph = {
        "nodes": [
            _line_item("01J0LI0000000000000000CC", "Cash", 5_000.0),
        ],
        "edges": [],
    }
    result = runner.run("01J0DEAL000000000000000003", graph)
    assert result.adjustments == []
    assert result.flags == []


def test_every_firing_emits_audit_event(runner) -> None:
    graph = {
        "nodes": [
            _line_item(
                "01J0LI0000000000000000DD",
                "OtherOperatingExpense",
                -80_000.0,
                one_off=True,
                one_off_amount=80_000.0,
            ),
            _line_item(
                "01J0LI0000000000000000EE",
                "Revenue",
                5_000_000.0,
                related_party_amount=900_000.0,
            ),
        ],
        "edges": [],
    }
    result = runner.run("01J0DEAL000000000000000004", graph)
    assert result.adjustments or result.flags
    # One audit event per firing, all carrying the audit contract.
    assert len(result.audit_events) == len(result.adjustments) + len(result.flags)
    for event in result.audit_events:
        assert event.rule_id
        assert event.rule_version
        assert event.deal_id == "01J0DEAL000000000000000004"
        assert 0.0 <= event.confidence <= 1.0
        assert event.input_refs, "audit event must record input_refs"
        assert event.output_refs, "audit event must record output_refs"
        assert event.action_type in {RuleActionType.ADJUSTMENT.value, RuleActionType.FLAG.value}
        assert event.actor == "fany-rules"


def test_release_version_recorded_on_result(runner) -> None:
    graph = {"nodes": [], "edges": []}
    result = runner.run("01J0DEAL000000000000000005", graph)
    assert result.release_version == "1.0.0"
