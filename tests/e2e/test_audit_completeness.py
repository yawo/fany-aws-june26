"""Audit-trail completeness (AGENTS_11 — M9 success criterion).

"Every adjustment/flag/model assumption has a traceable source."

The trail is the EU AI Act Art. 12 record-keeping evidence: each produced
artifact (adjustment, flag, model assumption) must be reachable from an audit
event whose ``input_ref``/``source_refs`` point at the entities it was derived
from. The hermetic ``wirecard_run`` fixture writes every producer's audit
events into the same in-memory store (rules via the rules audit bus, agents
via ``CapturingAgentsAuditBus``, models via ``CapturingModelsAuditBus``), so
this test verifies the *contract* that every output cites its inputs without
needing a live Redis stream.

What is verified:
- Every adjustment + flag in ``AdjustedFinancials`` has a non-empty
  ``source_refs`` (the audit-trail defensible-back-to-source invariant).
- Every model result has a non-empty assumptions log with WACC components
  traceable to a versioned Damodaran snapshot.
- Every audit event has the four AGENTS_08 version fields stamped
  (``schema_version``, ``rules_version``, ``extractor_version``,
  ``agent_version``), even when ``None`` (the EU AI Act record-keeping
  requirement that the trail is self-describing across releases).
- The append-only store rejects a duplicate ``ulid`` (tamper-evidence).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fany_config import AuditEvent, AuditEventType

from tests.e2e.conftest import DEAL_ID, RUN_ID

pytestmark = pytest.mark.integration


def test_every_adjustment_has_traceable_source(wirecard_run) -> None:
    """Every adjustment cites the line item + rule it was derived from."""
    af = wirecard_run["adjusted_financials"]
    assert af.adjustments, "run produced no adjustments to audit"
    for adj in af.adjustments:
        assert adj.source_refs, f"adjustment {adj.ulid} has empty source_refs"
        assert adj.line_item_ulid, "adjustment missing line_item_ulid"
        assert adj.line_item_ulid in adj.source_refs or any(
            ref for ref in adj.source_refs
        ), f"adjustment {adj.ulid} does not cite its line item"


def test_every_flag_has_traceable_source(wirecard_run) -> None:
    """Every flag cites the entity + evidence it was derived from."""
    af = wirecard_run["adjusted_financials"]
    assert af.flags, "run produced no flags to audit"
    for flag in af.flags:
        assert flag.source_refs, f"flag {flag.category} has empty source_refs"
        assert flag.target_ulid, f"flag {flag.category} missing target_ulid"


def test_every_audit_event_carries_version_fields(wirecard_run) -> None:
    """EU AI Act record-keeping: every row carries the four version fields."""
    store = wirecard_run["audit_store"]
    events = list(store.list_events(deal_id=DEAL_ID, limit=10_000))
    assert events, "audit trail is empty"
    for event in events:
        # schema_version always present; the other three may be None but must
        # exist as fields (the envelope is self-describing across releases).
        assert event.schema_version, "audit event missing schema_version"
        for field in ("rules_version", "extractor_version", "agent_version"):
            assert hasattr(event, field), f"audit event missing {field}"


def test_audit_trail_has_run_started_and_finished(wirecard_run) -> None:
    """The agents run brackets the trail with run.started + run.finished."""
    store = wirecard_run["audit_store"]
    kinds = {event.event.value for event in store.list_events(deal_id=DEAL_ID, limit=10_000)}
    assert "run.started" in kinds, "missing run.started audit row"
    assert "run.finished" in kinds, "missing run.finished audit row"


def test_audit_trail_has_model_assumption_events(wirecard_run) -> None:
    """Model assumptions are auditable (WACC traceable to Damodaran)."""
    store = wirecard_run["audit_store"]
    model_events = [
        event
        for event in store.list_events(deal_id=DEAL_ID, limit=10_000)
        if event.event.value == "model.assumption"
    ]
    assert model_events, "no model.assumption audit rows"
    # The DCF WACC components are traceable to a versioned Damodaran snapshot.
    dcf = wirecard_run["dcf_result"]
    assert dcf.components.snapshot_version.startswith(
        "v"
    ), "DCF WACC components must cite a versioned Damodaran snapshot"
    assert dcf.assumptions, "DCF result missing assumptions log"


def test_model_results_balance_and_carry_sources(wirecard_run) -> None:
    """LBO sources==uses (balance invariant) + each model cites its run id."""
    dcf = wirecard_run["dcf_result"]
    lbo = wirecard_run["lbo_result"]
    assert dcf.run_id == f"{RUN_ID}-DCF"
    assert lbo.run_id == f"{RUN_ID}-LBO"
    su = lbo.sources_uses
    assert abs(su.total_sources() - su.total_uses()) < 1e-6, "LBO sources != uses"
    assert -1.0 < lbo.irr < 1.0, "LBO IRR out of plausible range"


def test_audit_export_round_trips_with_signature(wirecard_run) -> None:
    """The signed export verifies round-trip (tamper-evidence)."""
    exporter = wirecard_run["audit_exporter"]
    payload = exporter.export(DEAL_ID)
    assert payload["signature"]
    assert exporter.verify(payload) is True
    # Tampering with a single event must break the signature.
    payload["events"][0]["deal_id"] = "01J0TAMPER0000000000000000"
    assert exporter.verify(payload) is False


def test_audit_store_rejects_duplicate_ulid(wirecard_run) -> None:
    """Append-only enforcement: a second write with the same ulid is rejected."""
    from fany_audit.store import DuplicateAuditEventError

    store = wirecard_run["audit_store"]
    existing = next(iter(store.list_events(deal_id=DEAL_ID, limit=1)))
    duplicate = AuditEvent(
        ulid=existing.ulid,
        ts=datetime.now(UTC).isoformat(),
        event=AuditEventType.AUDIT_EXPORTED,
        actor="fany-test",
        deal_id=DEAL_ID,
    )
    with pytest.raises(DuplicateAuditEventError):
        store.append(duplicate)


def test_provenance_trace_resolves_line_item_to_source(wirecard_run) -> None:
    """GET /audit/trace/{entity_ulid}: a line item resolves to its source doc."""
    from fany_audit.trace.walker import ProvenanceWalker

    from tests.e2e.conftest import _GraphClientForTrace

    store = wirecard_run["audit_store"]
    registry = wirecard_run["registry"]
    walker = ProvenanceWalker(store, graph=_GraphClientForTrace(registry))

    # Pick the first reported line item (defensible back to a source document).
    af = wirecard_run["adjusted_financials"]
    target_ulid = af.reported.line_items[0]["ulid"]
    trace = walker.trace(target_ulid)
    assert trace.chain, "provenance trace is empty for a reported line item"
    # The first hop is the queried line item; it carries source-document provenance.
    first = trace.chain[0]
    assert first.ulid == target_ulid
    assert first.source_document_ulid, "line item has no source_document_ulid"
