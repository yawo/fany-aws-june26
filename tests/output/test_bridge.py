"""EBITDA bridge: waterfall steps + reported->adjusted math (AGENTS_09)."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext
from pypdf import PdfReader


def test_bridge_has_reported_adjusted_and_at_least_one_step(output_context: OutputContext) -> None:
    bridge = output_context.bridge
    # Reported + adjusted terminal steps present.
    assert bridge.steps[0].is_reported is True
    assert bridge.steps[-1].is_adjusted is True
    # At least one labelled adjustment step (PRD: ≥1 labelled step).
    middle = [s for s in bridge.steps if not s.is_reported and not s.is_adjusted]
    assert len(middle) >= 1


def test_bridge_reported_to_adjusted_math_is_correct(output_context: OutputContext) -> None:
    bridge = output_context.bridge
    # The sum of the deltas equals adjusted - reported.
    deltas = sum(s.delta for s in bridge.steps if not s.is_reported and not s.is_adjusted)
    assert abs((bridge.adjusted_ebitda - bridge.reported_ebitda) - deltas) < 1e-6
    # The running total on the last step equals adjusted EBITDA.
    assert abs(bridge.steps[-1].running - bridge.adjusted_ebitda) < 1e-6
    # The first running total equals reported EBITDA.
    assert abs(bridge.steps[0].running - bridge.reported_ebitda) < 1e-6


def test_bridge_delta_pct_matches_materiality(output_context: OutputContext) -> None:
    bridge = output_context.bridge
    expected = (bridge.adjusted_ebitda - bridge.reported_ebitda) / abs(bridge.reported_ebitda)
    assert abs(bridge.delta_pct - expected) < 1e-9
    # +10% delta => material.
    assert bridge.materiality_flag == "material"


def test_bridge_waterfall_renders_in_analysis_pack(rendered) -> None:
    """The bridge is the single most important visual; it must render in the pack."""
    reader = PdfReader(io.BytesIO(rendered.analysis_pack_pdf))
    text = "".join(p.extract_text() or "" for p in reader.pages)
    assert "Quality of earnings bridge" in text
    assert "Reported EBITDA" in text
    assert "Adjusted EBITDA" in text


def test_bridge_each_step_carries_a_citation(output_context: OutputContext) -> None:
    bridge = output_context.bridge
    for step in bridge.steps:
        if step.is_reported:
            continue  # the reported anchor is the reported_financials entity
        assert step.citation is not None
        assert step.citation.entity_ulid  # non-empty
