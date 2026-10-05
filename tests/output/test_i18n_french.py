"""M16 gate: the one-pager (and analysis pack) render in French.

The beachhead deliverable is a French IC one-pager for a Belgian/French fund.
The renderer takes a ``language`` code and swaps its static chrome (section
headers, column titles, connective words) for the target language; engine
content passes through unchanged.
"""

from __future__ import annotations

import io

from fany_output.contracts import OutputContext
from fany_output.i18n import PACK_LABELS
from fany_output.render import PackRenderer
from pypdf import PdfReader


def _text(pdf: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf))
    return "".join(p.extract_text() or "" for p in reader.pages)


def test_label_keys_are_parity_across_languages() -> None:
    en = set(PACK_LABELS["en"])
    for lang, labels in PACK_LABELS.items():
        assert set(labels) == en, f"{lang} label keys diverge from en"


def test_one_pager_renders_in_french(output_context: OutputContext) -> None:
    ctx = output_context.model_copy(deep=True)
    ctx.signal.valuation.withheld = False  # exercise the valuation labels too
    rendered = PackRenderer().render(ctx, language="fr")
    text = _text(rendered.one_page_pdf)
    # French chrome present.
    assert "EBITDA ajusté" in text
    assert "Fourchette de valorisation" in text
    assert "Conclusion" in text  # "Bottom line"
    # English chrome gone (this is the gate: not a bilingual mush).
    assert "Adjusted EBITDA" not in text
    assert "Bottom line" not in text
    assert "Valuation range" not in text


def test_analysis_pack_renders_in_french(output_context: OutputContext) -> None:
    rendered = PackRenderer().render(output_context, language="fr")
    text = _text(rendered.analysis_pack_pdf)
    assert "Journal des ajustements" in text  # "Adjustment log"
    assert "Rapport des signaux d'alerte" in text  # "Red flags report"
    assert "Adjustment log" not in text


def test_unknown_language_falls_back_to_english(output_context: OutputContext) -> None:
    rendered = PackRenderer().render(output_context, language="xx")
    text = _text(rendered.one_page_pdf)
    assert "Adjusted EBITDA" in text


def test_default_render_is_still_english(output_context: OutputContext) -> None:
    rendered = PackRenderer().render(output_context)
    text = _text(rendered.one_page_pdf)
    assert "Adjusted EBITDA" in text
    assert "EBITDA ajusté" not in text
