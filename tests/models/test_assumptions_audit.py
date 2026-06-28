"""Assumptions audit: every assumption emitted to the audit bus (AGENTS_07)."""

from __future__ import annotations

from fany_models.assumptions import emit_assumptions


def test_dcf_assumptions_emitted_to_audit_bus(dcf_model, adjusted_financials, audit_bus) -> None:
    result = dcf_model.run(adjusted_financials, run_id="r1", audit_bus=audit_bus)
    # One event per recorded assumption.
    assert len(audit_bus.events) == len(result.assumptions.assumptions)
    for ev in audit_bus.events:
        assert ev["event"] == "model.assumption"
        assert ev["model"] == "dcf"
        assert ev["deal_id"] == adjusted_financials.deal_id
        assert ev["key"]
        assert "rationale" in ev and ev["rationale"]
        assert "source" in ev and ev["source"]
        assert "snapshot_version" in ev
    # At least one assumption cites the Damodaran snapshot.
    assert any(ev["source"].startswith("damodaran:") for ev in audit_bus.events)


def test_lbo_assumptions_emitted_to_audit_bus(lbo_model, adjusted_financials, audit_bus) -> None:
    result = lbo_model.run(adjusted_financials, run_id="r2", audit_bus=audit_bus)
    assert len(audit_bus.events) == len(result.assumptions.assumptions)
    for ev in audit_bus.events:
        assert ev["model"] == "lbo"
        assert ev["key"]


def test_emit_assumptions_is_idempotent_shape() -> None:
    # Direct call: emit_assumptions publishes one event per assumption row.
    from fany_models.assumptions import AssumptionsLog, CapturingAuditBus, ScenarioName

    log = AssumptionsLog(run_id="r", deal_id="d", model="dcf")
    log.add("k", "label", 1.0, rationale="r", source="s")
    bus = CapturingAuditBus()
    emit_assumptions(log, bus)
    assert len(bus.events) == 1
    assert bus.events[0]["scenario"] == ScenarioName.BASE.value
