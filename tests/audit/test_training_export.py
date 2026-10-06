"""test_training_export: audit trail -> /rules/export-training (AGENTS_08).

AGENTS_08 test contract: "audit trail for a fixture deal ->
POST /rules/export-training (via AGENTS_04 BFF) produces training examples with
correct input/output shape per docs/training_data_export.md."

This wires AGENTS_08's audit trail (rule-firing events with source_refs
resolvable to a document + page) to AGENTS_04's training export and asserts the
output shape matches the spec (input: graph slice + rule context; output:
adjustment decision + rationale).
"""

from __future__ import annotations

import os

from fany_audit.store import InMemoryAuditStore
from fany_audit.trace import ProvenanceWalker
from fany_config import AuditEventType
from fany_rules.pack import default_data_root, load_pack
from fany_rules.runner import RulesRunner
from fany_rules.store import InMemoryRuleStore
from fany_rules.training import build_training_records

DEAL = "01J0DEAL000000000000000001"
DOC = "01J0DOC000000000000000001"
LINE_ITEM = "01J0LI00000000000000LI01"


def _rules_runner_with_active_release() -> RulesRunner:
    store = InMemoryRuleStore()
    for rule in load_pack(default_data_root() / "cfi"):
        store.upsert_rule(rule)
    keys = [r.key for r in store.list_rules()]
    store.create_release("1.0.0", keys, notes="CFI base release")
    store.activate_release("1.0.0")
    from fany_rules.runner import NullAuditBus, NullFeedbackStream

    return RulesRunner(store=store, audit_bus=NullAuditBus(), feedback_stream=NullFeedbackStream())


def _graph_slice() -> dict:
    return {
        "nodes": [
            {
                "ulid": LINE_ITEM,
                "label": "LineItem",
                "canonical_ifrs": "OtherOperatingExpense",
                "value": -250_000.0,
                "currency": "EUR",
                "ifrs_confidence": 1.0,
                "source_document_ulid": DOC,
                "page": 4,
                "extra": {"one_off": True, "one_off_amount": 50_000.0},
            }
        ],
        "edges": [],
    }


def test_audit_trail_feeds_training_export() -> None:
    # 1. Run the rules engine over a fixture graph -> adjustment + audit events.
    runner = _rules_runner_with_active_release()
    result = runner.run(DEAL, _graph_slice())
    assert result.adjustments, "expected the one-off expense add-back to fire"

    # 2. Persist every rule-firing audit event to AGENTS_08's append-only store.
    audit_store = InMemoryAuditStore()
    from fany_config import AuditEvent

    for ev in result.audit_events:
        audit_store.append(
            AuditEvent(
                ts=f"2026-06-27T00:00:0{ev.ulid[-1]}+00:00",
                event=AuditEventType.RULE_FIRED,
                actor="fany-rules",
                deal_id=DEAL,
                rules_version=ev.rule_version,
                input_ref=ev.input_refs[0] if ev.input_refs else None,
                output_ref=ev.output_refs[0] if ev.output_refs else None,
                source_refs=list(ev.input_refs),
                confidence=ev.confidence,
                extra={
                    "rule_id": ev.rule_id,
                    "rule_version": ev.rule_version,
                    "action_type": ev.action_type,
                },
            )
        )

    # 3. The audit trail is traceable: the adjustment's source resolves to a
    #    document + page (AGENTS_08 "every number is defensible" invariant).
    walker = ProvenanceWalker(audit_store)
    adjustment_ulid = result.adjustments[0].ulid
    trace = walker.trace(adjustment_ulid)
    assert trace.entity_ulid == adjustment_ulid
    assert LINE_ITEM in {n.ulid for n in trace.chain}

    # 4. AGENTS_04 BFF: convert the firings to training examples. The export is
    #    gated by TRAINING_EXPORT_ENABLED in production; the shape builder itself
    #    is always callable (the gate is on the HTTP endpoint, not the builder).
    os.environ.pop("TRAINING_EXPORT_ENABLED", None)
    rules_by_key = {(r.id, r.version): r for r in runner.store.list_rules()}
    records = build_training_records(
        rules_by_key=rules_by_key,
        graph_slice=_graph_slice(),
        adjustments=result.adjustments,
        flags=result.flags,
        deal_id=DEAL,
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
    # The graph slice node in the training record carries source_document_ulid +
    # page (PRD: training corpus is itself defensible back to source).
    node = rec["input"]["graph_slice"]["nodes"][0]
    assert node["source_document_ulid"] == DOC
    assert node["page"] == 4
