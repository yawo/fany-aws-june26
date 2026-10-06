"""Training export: audit event fixture -> SFT example per docs/training_data_export.md (AGENTS_04).

AGENTS_04 test contract: "audit event fixture -> converts to a fine-tuning
training example per docs/training_data_export.md spec shape (input: graph
slice + rule context; output: adjustment decision + rationale)."
"""

from __future__ import annotations

from fany_rules.training import build_training_records, export_enabled, to_jsonl


def _graph_slice() -> dict:
    return {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000AA",
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": -250_000.0,
                "currency": "EUR",
                "source_document_ulid": "01J0DOC000000000000000001",
                "page": 4,
                "extra": {"one_off": True, "one_off_amount": 50_000.0},
            }
        ],
        "edges": [],
    }


def test_adjustment_firing_converts_to_training_record(runner) -> None:
    deal_id = "01J0DEAL000000000000000001"
    result = runner.run(deal_id, _graph_slice())
    assert result.adjustments
    rules_by_key = {(r.id, r.version): r for r in runner.store.list_rules()}
    records = build_training_records(
        rules_by_key=rules_by_key,
        graph_slice=_graph_slice(),
        adjustments=result.adjustments,
        flags=result.flags,
        deal_id=deal_id,
    )
    assert records
    rec = records[0]
    # Input shape per docs/training_data_export.md §3.
    assert set(rec["input"].keys()) == {"graph_slice", "rule_context"}
    assert rec["input"]["graph_slice"]["nodes"]
    assert rec["input"]["rule_context"]["ifrs_ref"]
    assert "condition" in rec["input"]["rule_context"]
    # Output shape: adjustment decision + rationale.
    assert rec["output"]["kind"] == "adjustment"
    assert rec["output"]["delta_amount"] == 50_000.0
    assert rec["output"]["rationale"]
    assert rec["output"]["source_refs"]
    # Determinism: re-running produces the same JSONL bytes.
    again = build_training_records(
        rules_by_key=rules_by_key,
        graph_slice=_graph_slice(),
        adjustments=result.adjustments,
        flags=result.flags,
        deal_id=deal_id,
    )
    assert to_jsonl(records) == to_jsonl(again)


def test_flag_firing_converts_to_training_record(runner) -> None:
    deal_id = "01J0DEAL000000000000000002"
    graph = {
        "nodes": [
            {
                "ulid": "01J0LI0000000000000000BB",
                "label": "LineItem",
                "canonical_ifrs": "Revenue",
                "value": 10_000_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": "01J0DOC000000000000000002",
                "page": 5,
                "extra": {"related_party_amount": 2_500_000.0},
            }
        ],
        "edges": [],
    }
    result = runner.run(deal_id, graph)
    assert result.flags
    rules_by_key = {(r.id, r.version): r for r in runner.store.list_rules()}
    records = build_training_records(
        rules_by_key=rules_by_key,
        graph_slice=graph,
        adjustments=result.adjustments,
        flags=result.flags,
        deal_id=deal_id,
    )
    flag_records = [r for r in records if r["output"]["kind"] == "flag"]
    assert flag_records
    rec = flag_records[0]
    assert rec["output"]["category"]
    assert rec["output"]["materiality"]
    assert rec["output"]["recommended_verification"]


def test_export_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("TRAINING_EXPORT_ENABLED", raising=False)
    assert export_enabled() is False


def test_export_enabled_when_flag_set(monkeypatch) -> None:
    monkeypatch.setenv("TRAINING_EXPORT_ENABLED", "true")
    assert export_enabled() is True
