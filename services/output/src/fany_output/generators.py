"""Gate-reaching PDF generators (AGENTS_22 / 23 / 24).

Standalone reportlab documents built directly from the published contracts,
kept out of the 800-line pack renderer so each is small and independently
testable:

- :func:`meeting_pack_pdf` (AGENTS_22) — the management-meeting question list.
- :func:`delta_memo_pdf` (AGENTS_23) — the one-page "what changed" memo.
- :func:`screening_pdf` (AGENTS_24) — the 2-page screening scan.

All three take a ``language`` and render template labels from :data:`LABELS`
(``en``/``fr``), so the France/Benelux beachhead gets French packs from the same
run data — numbers stay canonical, only labels translate.

# ponytail: the management question is templated from the flag, not LLM-written;
# swap in the judgment LLM category when generation quality matters.
"""

from __future__ import annotations

import io
from typing import Any

from fany_config import AnalysisDiff
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from fany_output.contracts import OutputContext, RedFlagRow

# Materiality rank so flags order high -> low regardless of source vocabulary.
_MATERIALITY_RANK = {"critical": 0, "high": 1, "material": 1, "medium": 2, "low": 3}

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "meeting_title": "Management Meeting Pack",
        "question": "Question to ask management",
        "why": "Why we are asking",
        "impact": "Estimated impact",
        "source": "Source",
        "response": "Management response",
        "memo_title": "Delta Memo — What Changed",
        "adj_ebitda": "Adjusted EBITDA",
        "moved_from": "moved from",
        "to": "to",
        "new_flags": "New flags",
        "closed_flags": "Flags resolved",
        "changed_adj": "Adjustments changed",
        "screening_title": "Screening Scan",
        "screening_banner": "SCREENING — NOT FULL FDD",
        "provisional": "Provisional signal",
        "top_flags": "Top red flags",
        "coverage": "Coverage — what was NOT analysed",
        "none": "None",
    },
    "fr": {
        "meeting_title": "Dossier de réunion de direction",
        "question": "Question à poser à la direction",
        "why": "Pourquoi cette question",
        "impact": "Impact estimé",
        "source": "Source",
        "response": "Réponse de la direction",
        "memo_title": "Note de variation — Ce qui a changé",
        "adj_ebitda": "EBITDA ajusté",
        "moved_from": "est passé de",
        "to": "à",
        "new_flags": "Nouveaux signaux",
        "closed_flags": "Signaux résolus",
        "changed_adj": "Ajustements modifiés",
        "screening_title": "Analyse de présélection",
        "screening_banner": "PRÉSÉLECTION — PAS UN FDD COMPLET",
        "provisional": "Signal provisoire",
        "top_flags": "Principaux signaux d'alerte",
        "coverage": "Couverture — ce qui n'a PAS été analysé",
        "none": "Aucun",
    },
}


def _labels(language: str) -> dict[str, str]:
    return LABELS.get(language, LABELS["en"])


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    navy = colors.HexColor("#0B1F3A")
    return {
        "title": ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=17,
                                 textColor=navy),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11,
                             textColor=navy, spaceBefore=8, spaceAfter=3),
        "body": ParagraphStyle("b", parent=base, fontSize=9.5, leading=12),
        "small": ParagraphStyle("s", parent=base, fontSize=8, leading=10,
                                textColor=colors.grey),
    }


def _eur(v: float | None) -> str:
    if v is None:
        return "—"
    sign = "-" if v < 0 else ""
    return f"{sign}€{abs(v):,.0f}"


def _footnote(flag: RedFlagRow) -> str:
    """AGENTS_20-style source ref (falls back to rule/entity id when no citation)."""
    doc = (flag.citation.entity_ulid if flag.citation else None) or flag.rule_id or flag.ulid
    return f"[{doc}]"


def _materiality_sort(flags: list[RedFlagRow]) -> list[RedFlagRow]:
    return sorted(
        flags,
        key=lambda f: (_MATERIALITY_RANK.get(f.materiality.lower(), 9), -(f.impact_estimate or 0)),
    )


def _build(story: list[Any], *, title: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm, title=title,
    )
    doc.build(story)
    return buf.getvalue()


def _question_for(flag: RedFlagRow, lab: dict[str, str]) -> str:
    """Templated management question derived from the flag."""
    return (
        f"Regarding {flag.category.replace('_', ' ')}: {flag.recommended_verification} "
        f"Please confirm the treatment and provide supporting documentation."
    )


def meeting_pack_pdf(
    ctx: OutputContext, *, materiality_threshold: float = 0.0, language: str = "en"
) -> bytes:
    """AGENTS_22 management-meeting pack: ranked, sourced questions + response boxes."""
    lab = _labels(language)
    s = _styles()
    flags = _materiality_sort(
        [f for f in ctx.red_flags if (f.impact_estimate or 0) >= materiality_threshold]
    )
    story: list[Any] = [
        Paragraph(f"{lab['meeting_title']} — {ctx.deal_id}", s["title"]),
        Paragraph(ctx.generated_at, s["small"]),
        Spacer(1, 6),
    ]
    for i, f in enumerate(flags, start=1):
        rows = [
            [Paragraph(f"<b>{i}. {lab['question']}</b>", s["body"]),
             Paragraph(_question_for(f, lab), s["body"])],
            [Paragraph(lab["why"], s["small"]), Paragraph(f.rationale, s["body"])],
            [Paragraph(lab["impact"], s["small"]),
             Paragraph(f"{_eur(f.impact_estimate)} · {lab['source']} {_footnote(f)}", s["body"])],
            [Paragraph(lab["response"], s["small"]), Paragraph("&nbsp;" * 2, s["body"])],
        ]
        t = Table(rows, colWidths=[38 * mm, None])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ("BACKGROUND", (0, 3), (0, 3), colors.whitesmoke),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 3), (-1, 3), 22),  # blank response box
        ]))
        story.append(t)
        story.append(Spacer(1, 8))
    return _build(story, title=f"{lab['meeting_title']} — {ctx.deal_id}")


def delta_memo_pdf(diff: AnalysisDiff, *, language: str = "en") -> bytes:
    """AGENTS_23 one-page delta memo from a structured :class:`AnalysisDiff`."""
    lab = _labels(language)
    s = _styles()
    ebitda = next((m for m in diff.metric_deltas if m.name == "adjusted_ebitda"), None)
    story: list[Any] = [
        Paragraph(f"{lab['memo_title']} — {diff.deal_id}", s["title"]),
        Paragraph(f"v{diff.from_version} → v{diff.to_version}", s["small"]),
        Spacer(1, 8),
    ]
    if ebitda is not None:
        story.append(Paragraph(
            f"<b>{lab['adj_ebitda']}</b> {lab['moved_from']} {_eur(ebitda.from_value)} "
            f"{lab['to']} {_eur(ebitda.to_value)} ({_eur(ebitda.delta)}).", s["body"]))
    story.append(Paragraph(f"{lab['new_flags']}", s["h2"]))
    story.append(Paragraph(
        ", ".join(f.category for f in diff.flags_opened) or lab["none"], s["body"]))
    story.append(Paragraph(f"{lab['closed_flags']}", s["h2"]))
    story.append(Paragraph(
        ", ".join(f.category for f in diff.flags_closed) or lab["none"], s["body"]))
    story.append(Paragraph(f"{lab['changed_adj']}", s["h2"]))
    for ch in diff.adjustments_changed:
        story.append(Paragraph(
            f"{ch.line_item_ulid} ({ch.rule_id or '—'}): "
            f"{_eur(ch.from_delta)} → {_eur(ch.to_delta)}", s["body"]))
    if not diff.adjustments_changed:
        story.append(Paragraph(lab["none"], s["body"]))
    return _build(story, title=f"{lab['memo_title']} — {diff.deal_id}")


def screening_pdf(ctx: OutputContext, *, language: str = "en") -> bytes:
    """AGENTS_24 2-page screening scan with the honest NOT-FULL-FDD disclaimer."""
    lab = _labels(language)
    s = _styles()
    banner = Table([[Paragraph(f"<b>{lab['screening_banner']}</b>",
                               ParagraphStyle("w", parent=s["body"], textColor=colors.white))]],
                   colWidths=[None])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#B45309")),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    sig = ctx.signal
    story: list[Any] = [
        Paragraph(f"{lab['screening_title']} — {ctx.deal_id}", s["title"]),
        Spacer(1, 4), banner, Spacer(1, 8),
        Paragraph(lab["provisional"], s["h2"]),
        Paragraph(f"{sig.signal.value} · QoE {sig.qoe.value} · "
                  f"{lab['adj_ebitda']} {_eur(sig.adjusted_ebitda)}", s["body"]),
        Paragraph(lab["top_flags"], s["h2"]),
    ]
    for i, f in enumerate(_materiality_sort(ctx.red_flags)[:5], start=1):
        story.append(Paragraph(
            f"{i}. [{f.materiality}] {f.category} — {_eur(f.impact_estimate)} "
            f"{_footnote(f)}", s["body"]))
    story.append(Paragraph(lab["coverage"], s["h2"]))
    missing = ctx.coverage.missing or []
    story.append(Paragraph(
        ", ".join(str(m.get("doc_type", m)) for m in missing) or lab["none"], s["body"]))
    return _build(story, title=f"{lab['screening_title']} — {ctx.deal_id}")


__all__ = ["LABELS", "delta_memo_pdf", "meeting_pack_pdf", "screening_pdf"]
