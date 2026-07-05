"""Adjustment log: each entry has rule/standard + confidence (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext
from pypdf import PdfReader


def test_each_adjustment_has_rule_or_standard_and_confidence(output_context: OutputContext) -> None:
    for row in output_context.adjustments:
        assert row.rule_id or row.ifrs_ref, "adjustment must cite a CFI rule or accounting standard"
        assert 0.0 <= row.confidence <= 1.0
        assert row.confidence_band in {"High", "Medium", "Requires Verification"}
        assert row.citation.entity_ulid


def test_adjustment_log_renders_in_pack(output_context: OutputContext, rendered) -> None:
    text = "".join(
        p.extract_text() or "" for p in PdfReader(io.BytesIO(rendered.analysis_pack_pdf)).pages
    )
    assert "Adjustment log" in text
    for row in output_context.adjustments:
        # The rule id appears in the rendered table.
        assert row.rule_id in text


def test_adjustment_rows_carry_source_ref_footnote(
    output_context: OutputContext, rendered
) -> None:
    """AGENTS_20: each adjustment line gets a short, chaseable [D#] footnote.

    A raw 26-char ULID is unchaseable in print; the inline marker is a short
    code and the legend maps it back to the audit entity.
    """
    # The row carries the source refs from the AdjustmentLine.
    row = next(r for r in output_context.adjustments if r.source_refs)
    ref = row.source_refs[0]
    text = "".join(
        p.extract_text() or "" for p in PdfReader(io.BytesIO(rendered.analysis_pack_pdf)).pages
    )
    # Inline marker is a short code, not the raw ULID...
    assert "[D1]" in text
    assert f"[{ref}]" not in text
    # ...and the legend maps the code back to the resolvable audit entity.
    assert ref in text


def test_confidence_band_thresholds() -> None:
    from fany_output.pack_service import _confidence_band

    assert _confidence_band(0.9) == "High"
    assert _confidence_band(0.7) == "Medium"
    assert _confidence_band(0.5) == "Requires Verification"


def test_adjustment_rows_match_input(adjusted_financials, output_context: OutputContext) -> None:
    assert len(output_context.adjustments) == len(adjusted_financials.adjustments)
    for adj in adjusted_financials.adjustments:
        # The step label includes the rule id; the row carries the canonical label.
        assert any(r.delta_amount == adj.delta_amount for r in output_context.adjustments)
