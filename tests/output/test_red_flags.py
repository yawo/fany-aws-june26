"""Red flags report: ranked by materiality; verification steps present (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext, materiality_rank
from pypdf import PdfReader


def test_red_flags_sorted_by_materiality(output_context: OutputContext) -> None:
    flags = output_context.red_flags
    ranks = [materiality_rank(f.materiality) for f in flags]
    assert ranks == sorted(ranks), "red flags must be ranked by materiality"


def test_each_red_flag_has_impact_confidence_and_verification(
    output_context: OutputContext,
) -> None:
    for f in output_context.red_flags:
        assert f.impact_estimate is not None, "each flag has an estimated financial impact"
        assert 0.0 <= f.confidence <= 1.0
        assert f.recommended_verification, "each flag has a recommended verification step"
        assert f.citation.entity_ulid


def test_red_flags_report_renders_in_pack(output_context: OutputContext, rendered) -> None:
    text = "".join(
        p.extract_text() or "" for p in PdfReader(io.BytesIO(rendered.analysis_pack_pdf)).pages
    )
    assert "Red flags report" in text
    for f in output_context.red_flags:
        assert f.category in text


def test_top3_flags_on_one_page_match_ranked_list(output_context: OutputContext) -> None:
    top = output_context.signal.top_flags
    assert len(top) == min(3, len(output_context.red_flags))
    # Top-3 are the first three of the ranked list.
    assert top == output_context.red_flags[:3]
