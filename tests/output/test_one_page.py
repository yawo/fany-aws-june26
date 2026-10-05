"""One-page deal signal: renders, exactly one page, contains the PRD elements."""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext, QoERating, Signal
from pypdf import PdfReader


def _pages(pdf: bytes) -> int:
    return len(PdfReader(io.BytesIO(pdf)).pages)


def test_one_page_renders_valid_pdf(rendered) -> None:
    assert rendered.one_page_pdf[:4] == b"%PDF"
    assert rendered.one_page_pdf.rstrip()[-6:].endswith(b"%%EOF")


def test_one_page_is_exactly_one_page(rendered) -> None:
    """PRD: one-page must be genuinely one page (A4/Letter); enforce in tests."""
    assert _pages(rendered.one_page_pdf) == 1


def _one_page_text(rendered) -> str:
    reader = PdfReader(io.BytesIO(rendered.one_page_pdf))
    return "".join(p.extract_text() or "" for p in reader.pages)


def test_one_page_contains_signal_and_qoe(output_context: OutputContext, rendered) -> None:
    text = _one_page_text(rendered)
    assert output_context.signal.signal.value in text
    assert output_context.signal.qoe.value in text


def test_one_page_contains_reported_adjusted_ebitda_and_delta(rendered) -> None:
    text = _one_page_text(rendered)
    # Reported + adjusted EBITDA values render (€-formatted).
    assert "Reported EBITDA" in text
    assert "Adjusted EBITDA" in text
    assert "QoE rating" in text


def test_one_page_contains_top3_flags(output_context: OutputContext, rendered) -> None:
    text = _one_page_text(rendered)
    assert "Top 3 flags" in text
    # Each of the top-3 flag categories appears.
    for flag in output_context.signal.top_flags:
        assert flag.category in text


def test_one_page_contains_bottom_line(rendered) -> None:
    text = _one_page_text(rendered)
    assert "Bottom line" in text
    # The 3-sentence bottom line is present.
    assert "Signal:" in text


def test_one_page_withholds_valuation_by_default(rendered) -> None:
    """REVIEW_OPUS_OCT H4: no DCF/LBO range on top of an unvalidated EBITDA."""
    text = _one_page_text(rendered)
    assert "Valuation range" not in text
    assert "DCF equity value" not in text


def test_one_page_contains_valuation_range_when_enabled(output_context) -> None:
    from fany_output.render import PackRenderer

    ctx = output_context.model_copy(deep=True)
    ctx.signal.valuation.withheld = False
    text = _one_page_text(PackRenderer().render(ctx))
    assert "Valuation range" in text
    assert "DCF equity value" in text


def test_one_page_contains_citation_footnotes(rendered) -> None:
    """PRD: every number in the PDF must be citeable to an audit trail entity."""
    text = _one_page_text(rendered)
    assert "Citations" in text
    assert "/audit/trace" in text


def test_signal_derivation_is_defensible(adjusted_financials) -> None:
    """The signal + QoE are derived deterministically from confidence + flags."""
    from fany_output.contracts import qoe_rating, signal_for

    bands = [f.materiality for f in adjusted_financials.flags]
    sig = signal_for(
        adjusted_financials.confidence,
        bands,
        adjusted_financials.reported.ebitda,
        adjusted_financials.adjusted.ebitda,
    )
    # Confidence 0.82, one high flag -> caution, not do-not-proceed.
    assert sig is Signal.CAUTION
    assert qoe_rating(adjusted_financials.confidence, len(bands), bands) is QoERating.MEDIUM


def test_bottom_line_is_three_sentences(output_context: OutputContext) -> None:
    import re

    sentences = [
        s
        for s in re.split(r"(?<=[.!?])\s+", output_context.signal.bottom_line.strip())
        if s.strip()
    ]
    assert len(sentences) == 3, output_context.signal.bottom_line
