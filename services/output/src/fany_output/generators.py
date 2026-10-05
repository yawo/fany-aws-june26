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
import re
from typing import Any

from fany_config import AnalysisDiff
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from fany_output.contracts import OutputContext, RedFlagRow, SourceRef, materiality_rank

# Reuse the pack renderer's brand-aware helpers so the meeting/screening/delta
# packs honour the same white-label brand (AGENTS_19) and €-formatting as the
# analysis pack — no divergent hardcoded navy, no duplicated money formatter.
from fany_output.render.renderer import BrandConfig, _eur, _styles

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
        "q_regarding": "Regarding",
        "q_confirm": "Please confirm the treatment and provide supporting documentation.",
        "sources": "Source documents",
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
        "q_regarding": "Concernant",
        "q_confirm": "Merci de confirmer le traitement et de fournir les justificatifs.",
        "sources": "Documents sources",
    },
}


def _labels(language: str) -> dict[str, str]:
    return LABELS.get(language, LABELS["en"])


_RAW_PAGE_RE = re.compile(r"(?:#|:)p(?:age)?\.?(\d+)", re.IGNORECASE)


def _source_ref_id(source_ref: SourceRef | str) -> str:
    if isinstance(source_ref, SourceRef):
        return source_ref.document_id
    raw = str(source_ref)
    marker = _RAW_PAGE_RE.search(raw)
    if marker is not None:
        return raw[: marker.start()].rstrip("#:")
    return raw


def _source_ref_page(source_ref: SourceRef | str) -> int | None:
    if isinstance(source_ref, SourceRef):
        return source_ref.page
    marker = _RAW_PAGE_RE.search(str(source_ref))
    if marker is None:
        return None
    try:
        return int(marker.group(1))
    except ValueError:
        return None


def _footnote(flag: RedFlagRow, codes: dict[str, str], pages: dict[str, set[int]]) -> str:
    """AGENTS_20 source ref as a short, chaseable code ``[D# p.N]``.

    ``codes`` is a per-pack registry mapping each audit entity to a stable
    short code (D1, D2, ...); the pack's legend maps the code back to the
    entity so a printed marker is chaseable, not a raw 26-char ULID.
    """
    source_ref: SourceRef | str = (
        flag.source_refs[0]
        if flag.source_refs
        else (flag.citation.entity_ulid if flag.citation else None) or flag.rule_id or flag.ulid
    )
    ref = _source_ref_id(source_ref)
    page = _source_ref_page(source_ref)
    code = codes.get(ref)
    if code is None:
        code = f"D{len(codes) + 1}"
        codes[ref] = code
    if page is not None:
        pages.setdefault(ref, set()).add(page)
        return f"[{code} p.{page}]"
    return f"[{code}]"


def _doc_legend(
    codes: dict[str, str], pages: dict[str, set[int]], lab: dict[str, str], s: dict[str, Any]
) -> list[Any]:
    """Footer legend mapping each ``[D#]`` back to its audit entity."""
    if not codes:
        return []
    lines = "<br/>".join(
        f"[{code}] audit entity {ref}"
        + (
            f" p.{', '.join(str(p) for p in sorted(pages.get(ref, set())))}"
            if pages.get(ref)
            else ""
        )
        for ref, code in codes.items()
    )
    return [
        Spacer(1, 10),
        Paragraph(f"{lab['sources']} (GET /audit/trace/{{entity_ulid}}):<br/>{lines}", s["small"]),
    ]


def _materiality_sort(flags: list[RedFlagRow]) -> list[RedFlagRow]:
    # Use the shared contracts.materiality_rank so the meeting/screening packs
    # order flags identically to the analysis pack (no divergent local map).
    return sorted(
        flags,
        key=lambda f: (materiality_rank(f.materiality), -(f.impact_estimate or 0)),
    )


def _build(story: list[Any], *, title: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
    )
    doc.build(story)
    return buf.getvalue()


def _question_for(flag: RedFlagRow, lab: dict[str, str]) -> str:
    """Templated management question derived from the flag.

    Template scaffolding is localised; the flag's ``recommended_verification`` is
    canonical engine content and stays as produced (template-level i18n only).
    """
    return (
        f"{lab['q_regarding']} {flag.category.replace('_', ' ')}: "
        f"{flag.recommended_verification} {lab['q_confirm']}"
    )


MEETING_QUESTION_PROMPT_VERSION = "meeting-q-v1"
"""P1 #10: the question-generation prompt is versioned so a pack can be tied
back to the exact prompt that wrote its questions."""


def llm_question_fn(chat: Any | None = None) -> Any:
    """Judgment-category management-question writer (P1 #10).

    Returns ``question_fn(flag, language) -> str | None`` for
    :func:`meeting_pack_pdf`. ``None`` (or any LLM failure / empty reply) makes
    the pack fall back to the template question — generation quality upgrades
    the prose, never gates the pack. ``chat`` is ``fany_llm.chat_complete``-
    shaped and injectable so tests stay hermetic.
    """

    def _ask(flag: RedFlagRow, language: str) -> str | None:
        lang = "French" if language == "fr" else "English"
        prompt = (
            f"You are a due-diligence partner preparing a management meeting. "
            f"Write ONE sharp, specific question (in {lang}) to ask management "
            f"about this red flag. Ask only about the facts given — do not "
            f"invent figures. Reply with the question only.\n"
            f"Category: {flag.category}\n"
            f"Finding: {flag.rationale}\n"
            f"Suggested verification: {flag.recommended_verification}\n"
        )
        messages = [{"role": "user", "content": prompt}]
        try:
            if chat is None:
                from fany_llm import chat_complete

                raw = chat_complete("judgment", messages)
            else:
                raw = chat("judgment", messages)
        except Exception:
            return None
        text = " ".join(str(raw).split())
        return text or None

    return _ask


def meeting_pack_pdf(
    ctx: OutputContext,
    *,
    materiality_threshold: float = 0.0,
    language: str = "en",
    brand: BrandConfig | None = None,
    question_fn: Any | None = None,
) -> bytes:
    """AGENTS_22 management-meeting pack: ranked, sourced questions + response boxes.

    ``question_fn(flag, language) -> str | None`` (see :func:`llm_question_fn`)
    upgrades the templated question to LLM prose; ``None`` per flag falls back
    to the template."""
    lab = _labels(language)
    s = _styles(brand)
    flags = _materiality_sort(
        [f for f in ctx.red_flags if (f.impact_estimate or 0) >= materiality_threshold]
    )
    codes: dict[str, str] = {}
    pages: dict[str, set[int]] = {}
    story: list[Any] = [
        Paragraph(f"{lab['meeting_title']} — {ctx.deal_id}", s["title"]),
        Paragraph(ctx.generated_at, s["small"]),
        Spacer(1, 6),
    ]
    for i, f in enumerate(flags, start=1):
        rows = [
            [
                Paragraph(f"<b>{i}. {lab['question']}</b>", s["body"]),
                Paragraph(
                    (question_fn(f, language) if question_fn is not None else None)
                    or _question_for(f, lab),
                    s["body"],
                ),
            ],
            [Paragraph(lab["why"], s["small"]), Paragraph(f.rationale, s["body"])],
            [
                Paragraph(lab["impact"], s["small"]),
                Paragraph(
                    f"{_eur(f.impact_estimate)} · {lab['source']} {_footnote(f, codes, pages)}",
                    s["body"],
                ),
            ],
            [Paragraph(lab["response"], s["small"]), Paragraph("&nbsp;" * 2, s["body"])],
        ]
        t = Table(rows, colWidths=[38 * mm, None])
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                    ("BACKGROUND", (0, 3), (0, 3), colors.whitesmoke),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 3), (-1, 3), 22),  # blank response box
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 8))
    story.extend(_doc_legend(codes, pages, lab, s))
    return _build(story, title=f"{lab['meeting_title']} — {ctx.deal_id}")


def delta_memo_pdf(
    diff: AnalysisDiff, *, language: str = "en", brand: BrandConfig | None = None
) -> bytes:
    """AGENTS_23 one-page delta memo from a structured :class:`AnalysisDiff`."""
    lab = _labels(language)
    s = _styles(brand)
    ebitda = next((m for m in diff.metric_deltas if m.name == "adjusted_ebitda"), None)
    story: list[Any] = [
        Paragraph(f"{lab['memo_title']} — {diff.deal_id}", s["title"]),
        Paragraph(f"v{diff.from_version} → v{diff.to_version}", s["small"]),
        Spacer(1, 8),
    ]
    if ebitda is not None:
        story.append(
            Paragraph(
                f"<b>{lab['adj_ebitda']}</b> {lab['moved_from']} {_eur(ebitda.from_value)} "
                f"{lab['to']} {_eur(ebitda.to_value)} ({_eur(ebitda.delta)}).",
                s["body"],
            )
        )
    story.append(Paragraph(f"{lab['new_flags']}", s["h2"]))
    story.append(
        Paragraph(", ".join(f.category for f in diff.flags_opened) or lab["none"], s["body"])
    )
    story.append(Paragraph(f"{lab['closed_flags']}", s["h2"]))
    story.append(
        Paragraph(", ".join(f.category for f in diff.flags_closed) or lab["none"], s["body"])
    )
    story.append(Paragraph(f"{lab['changed_adj']}", s["h2"]))
    for ch in diff.adjustments_changed:
        story.append(
            Paragraph(
                f"{ch.line_item_ulid} ({ch.rule_id or '—'}): "
                f"{_eur(ch.from_delta)} → {_eur(ch.to_delta)}",
                s["body"],
            )
        )
    if not diff.adjustments_changed:
        story.append(Paragraph(lab["none"], s["body"]))
    return _build(story, title=f"{lab['memo_title']} — {diff.deal_id}")


def screening_pdf(
    ctx: OutputContext, *, language: str = "en", brand: BrandConfig | None = None
) -> bytes:
    """AGENTS_24 2-page screening scan with the honest NOT-FULL-FDD disclaimer."""
    lab = _labels(language)
    s = _styles(brand)
    banner = Table(
        [
            [
                Paragraph(
                    f"<b>{lab['screening_banner']}</b>",
                    ParagraphStyle("w", parent=s["body"], textColor=colors.white),
                )
            ]
        ],
        colWidths=[None],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#B45309")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    sig = ctx.signal
    story: list[Any] = [
        Paragraph(f"{lab['screening_title']} — {ctx.deal_id}", s["title"]),
        Spacer(1, 4),
        banner,
        Spacer(1, 8),
        Paragraph(lab["provisional"], s["h2"]),
        Paragraph(
            f"{sig.signal.value} · QoE {sig.qoe.value} · "
            f"{lab['adj_ebitda']} {_eur(sig.adjusted_ebitda)}",
            s["body"],
        ),
        Paragraph(lab["top_flags"], s["h2"]),
    ]
    codes: dict[str, str] = {}
    pages: dict[str, set[int]] = {}
    for i, f in enumerate(_materiality_sort(ctx.red_flags)[:5], start=1):
        story.append(
            Paragraph(
                f"{i}. [{f.materiality}] {f.category} — {_eur(f.impact_estimate)} "
                f"{_footnote(f, codes, pages)}",
                s["body"],
            )
        )
    story.append(Paragraph(lab["coverage"], s["h2"]))
    missing = ctx.coverage.missing or []
    story.append(
        Paragraph(", ".join(str(m.get("doc_type", m)) for m in missing) or lab["none"], s["body"])
    )
    story.extend(_doc_legend(codes, pages, lab, s))
    return _build(story, title=f"{lab['screening_title']} — {ctx.deal_id}")


_COMPLIANCE_LABELS = {
    "en": {
        "annex_title": "AI Disclosure Annex (EU AI Act Art. 13)",
        "models": "Models used (per category)",
        "rules": "Rules engine version",
        "confidence": "Confidence methodology",
        "human": "Human review points",
        "data": "Data handling & retention",
        "retention": "Audit retention",
        "years": "years",
        "sec_title": "Vendor Security Pack",
        "version": "Version",
        "none": "—",
        # Request-list headings: keep in sync with fany_ingestion.request_list
        # _LABELS (the .txt and the PDF are the same advisor deliverable).
        "req_title": "Document request list",
        "why": "Why",
        "blocks": "Blocks",
    },
    "fr": {
        "annex_title": "Annexe de divulgation IA (Règlement IA, art. 13)",
        "models": "Modèles utilisés (par catégorie)",
        "rules": "Version du moteur de règles",
        "confidence": "Méthodologie de confiance",
        "human": "Points de revue humaine",
        "data": "Traitement des données et conservation",
        "retention": "Conservation de l'audit",
        "years": "ans",
        "sec_title": "Dossier de sécurité fournisseur",
        "version": "Version",
        "none": "—",
        "req_title": "Liste de documents demandés",
        "why": "Pourquoi",
        "blocks": "Bloque",
    },
}


def disclosure_annex_pdf(
    annex: Any, *, language: str = "en", brand: BrandConfig | None = None
) -> bytes:
    """AGENTS_30 per-deal AI disclosure annex from a :class:`DisclosureAnnex`.

    Names the real models + rule versions the run recorded — Article 13 as a
    deliverable, not a claim.
    """
    lab = _COMPLIANCE_LABELS.get(language, _COMPLIANCE_LABELS["en"])
    s = _styles(brand)
    data = annex.as_dict()
    story: list[Any] = [
        Paragraph(f"{lab['annex_title']} — {data['deal_id']}", s["title"]),
        Spacer(1, 8),
        Paragraph(lab["models"], s["h2"]),
    ]
    models = data["models_by_category"]
    story.append(
        Paragraph(
            "; ".join(f"{cat}: {model}" for cat, model in sorted(models.items())) or lab["none"],
            s["body"],
        )
    )
    story.append(Paragraph(lab["rules"], s["h2"]))
    story.append(Paragraph(", ".join(data["rule_versions"]) or lab["none"], s["body"]))
    story.append(Paragraph(lab["confidence"], s["h2"]))
    story.append(Paragraph(str(data["confidence_method"]), s["body"]))
    story.append(Paragraph(lab["human"], s["h2"]))
    for point in data["human_review_points"]:
        story.append(Paragraph(f"• {point}", s["body"]))
    story.append(Paragraph(lab["data"], s["h2"]))
    story.append(Paragraph(str(data["data_handling"]), s["body"]))
    story.append(
        Paragraph(f"{lab['retention']}: {data['retention_years']} {lab['years']}.", s["small"])
    )
    return _build(story, title=f"{lab['annex_title']} — {data['deal_id']}")


def vendor_security_pack_pdf(
    pack: dict[str, Any], *, language: str = "en", brand: BrandConfig | None = None
) -> bytes:
    """AGENTS_30 vendor security pack PDF from :func:`compliance.vendor_security_pack`."""
    lab = _COMPLIANCE_LABELS.get(language, _COMPLIANCE_LABELS["en"])
    s = _styles(brand)
    story: list[Any] = [
        Paragraph(lab["sec_title"], s["title"]),
        Paragraph(f"{lab['version']} {pack['version']}", s["small"]),
        Spacer(1, 8),
    ]
    for question, answer in pack["answers"].items():
        story.append(Paragraph(question.replace("_", " ").title(), s["h2"]))
        story.append(Paragraph(str(answer), s["body"]))
    return _build(story, title=lab["sec_title"])


def document_request_list_pdf(
    deal_id: str,
    items: list[dict[str, Any]],
    *,
    language: str = "en",
    brand: BrandConfig | None = None,
) -> bytes:
    """AGENTS_31 ranked document request list PDF (en/fr)."""
    lab = _COMPLIANCE_LABELS.get(language, _COMPLIANCE_LABELS["en"])
    s = _styles(brand)
    story: list[Any] = [
        Paragraph(f"{lab['req_title']} — {deal_id}", s["title"]),
        Spacer(1, 8),
    ]
    for i, item in enumerate(items, start=1):
        story.append(Paragraph(f"{i}. {item['kind']}", s["h2"]))
        story.append(Paragraph(f"{lab['why']}: {item['why']}", s["body"]))
        story.append(Paragraph(f"{lab['blocks']}: {item['blocks']}", s["body"]))
    return _build(story, title=f"{lab['req_title']} — {deal_id}")


__all__ = [
    "LABELS",
    "delta_memo_pdf",
    "disclosure_annex_pdf",
    "document_request_list_pdf",
    "meeting_pack_pdf",
    "screening_pdf",
    "vendor_security_pack_pdf",
]
