"""Data room coverage map: lists analysed, missing, requested (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext
from pypdf import PdfReader


def test_coverage_map_has_all_three_buckets(output_context: OutputContext) -> None:
    cov = output_context.coverage
    # PRD: "Documents analysed, documents missing, documents requested but not received."
    assert cov.analysed
    assert cov.missing
    assert cov.requested
    assert cov.counts["analysed"] >= 1
    assert cov.counts["missing"] >= 1
    assert cov.counts["requested"] >= 1


def test_coverage_map_renders_in_pack(output_context: OutputContext, rendered) -> None:
    text = "".join(
        p.extract_text() or "" for p in PdfReader(io.BytesIO(rendered.analysis_pack_pdf)).pages
    )
    assert "Data room coverage map" in text
    assert "Analysed" in text
    assert "Missing" in text
    assert "Requested" in text


def test_coverage_map_pulls_from_agents_01_shape(coverage_loader) -> None:
    raw = coverage_loader.load("01J0DEAL000000000000000001")
    # AGENTS_01 coverage endpoint shape (consumed by AGENTS_09 per the PRD).
    for key in ("analysed", "missing", "requested", "counts"):
        assert key in raw
