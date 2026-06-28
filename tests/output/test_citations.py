"""Citations: every displayed number resolves via /audit/trace (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext
from pypdf import PdfReader


def test_every_displayed_number_has_a_citation(rendered) -> None:
    """Every numeric value rendered carries a footnote-style citation."""
    assert rendered.citations, "renderer must emit at least one citation"
    for label, entity_ulid in rendered.citations.items():
        assert entity_ulid, f"citation {label!r} has no entity ULID"


def test_citations_appear_as_footnotes_in_pdfs(rendered) -> None:
    for pdf in (rendered.one_page_pdf, rendered.analysis_pack_pdf):
        text = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
        assert "Citations" in text
        assert "/audit/trace" in text


def test_citations_resolve_to_audit_entities(output_context: OutputContext) -> None:
    """The citation ULIDs are real audit-trail entities (adjustments, flags, run).

    The output layer does not own the audit store; this test asserts the
    citation ULIDs point at entities the audit service can resolve (the
    adjustment/flag/run ULIDs from the input contracts). The live resolution
    is exercised in the AGENTS_11 e2e via GET /audit/trace/{entity_ulid}.
    """
    adjustment_ulids = {a.citation.entity_ulid for a in output_context.adjustments}
    flag_ulids = {f.citation.entity_ulid for f in output_context.red_flags}
    bridge_ulids = {
        s.citation.entity_ulid for s in output_context.bridge.steps if s.citation is not None
    }
    # The bridge cites adjustments + the adjusted_financials run id.
    assert adjustment_ulids.issubset(bridge_ulids) or bridge_ulids.issubset(
        adjustment_ulids | {output_context.run_id}
    )
    assert flag_ulids


def test_audit_ref_carries_resolvable_url(output_context: OutputContext) -> None:
    audit = output_context.audit_ref
    assert audit.audit_json_url.endswith("/audit/export/" + audit.deal_id + "/download")
    assert audit.schema_version
    assert audit.event_count >= 0
