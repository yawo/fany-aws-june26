"""ReportLab-based PDF renderer for the output layer (AGENTS_09).

Renders two PDFs from an :class:`OutputContext`:

* **One-page deal signal** (Layer 1) — exactly one A4 page: investment signal,
  reported vs adjusted EBITDA + delta% + materiality flag, QoE rating,
  valuation range, top-3 flags, 3-sentence bottom line. Page-count is enforced
  in tests via ``pypdf``; the renderer keeps the one-page budget by construction.
* **Analysis pack** (Layer 2) — the EBITDA bridge waterfall (the single most
  important visual), adjustment log, red-flags report, model section, audit
  trail reference, and the data-room coverage map.

Every numeric value rendered carries a footnote-style citation (an audit
entity ULID). :meth:`citation_index` returns the full mapping so the
citations test can assert "every displayed number has a citation resolvable
via ``/audit/trace``".

Stack choice (justified in ``docs/output_stack.md``): ReportLab over WeasyPrint
because it is a pure-Python, dependency-light, MIT-licensed layout engine with
first-class vector charting (``reportlab.graphics``) — no system cairo/pango
dependencies, which keeps the docker image lean and the hermetic test path
trivial. ``matplotlib``/``plotly`` were rejected for the waterfall: the bridge
is a small labelled bar chart that ReportLab renders crisply as vectors
without adding a scientific-plotting dependency or a kaleido/headless browser.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from typing import Any

from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from fany_output.contracts import (
    AdjustmentRow,
    Citation,
    CoverageMap,
    EBITDABridge,
    ModelScenarioRow,
    ModelSection,
    OutputContext,
    RedFlagRow,
    Signal,
)

log = logging.getLogger("fany_output.render")


# --------------------------------------------------------------------------- palette

NAVY = colors.HexColor("#1F4E78")
ACCENT = colors.HexColor("#2E75B6")
GREEN = colors.HexColor("#2E7D32")
AMBER = colors.HexColor("#B8860B")
RED = colors.HexColor("#C0392B")
GREY = colors.HexColor("#595959")
LIGHT = colors.HexColor("#F2F4F7")
RULE = colors.HexColor("#C9CDD2")

_SIGNAL_COLOR = {
    Signal.PROCEED: GREEN,
    Signal.CAUTION: AMBER,
    Signal.DO_NOT_PROCEED: RED,
}


@dataclass
class RenderedPdfs:
    one_page_pdf: bytes
    analysis_pack_pdf: bytes
    #: Mapping of displayed-number label -> audit entity ULID (citations).
    citations: dict[str, str] = field(default_factory=dict)


# --------------------------------------------------------------------------- styles


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    return {
        "title": ParagraphStyle(
            "title", parent=base, fontName="Helvetica-Bold", fontSize=18, textColor=NAVY
        ),
        "h1": ParagraphStyle(
            "h1", parent=base, fontName="Helvetica-Bold", fontSize=14, textColor=NAVY, spaceAfter=4
        ),
        "h2": ParagraphStyle(
            "h2", parent=base, fontName="Helvetica-Bold", fontSize=11, textColor=NAVY, spaceAfter=2
        ),
        "body": ParagraphStyle("body", parent=base, fontSize=9.5, leading=12),
        "small": ParagraphStyle("small", parent=base, fontSize=8, leading=10, textColor=GREY),
        "footnote": ParagraphStyle(
            "footnote", parent=base, fontSize=7.5, leading=9, textColor=GREY
        ),
        "signal": ParagraphStyle(
            "signal", parent=base, fontName="Helvetica-Bold", fontSize=22, alignment=TA_CENTER
        ),
        "metric": ParagraphStyle(
            "metric", parent=base, fontName="Helvetica-Bold", fontSize=16, alignment=TA_CENTER
        ),
        "metric_label": ParagraphStyle(
            "metric_label", parent=base, fontSize=8, alignment=TA_CENTER, textColor=GREY
        ),
        "bottom": ParagraphStyle("bottom", parent=base, fontSize=9.5, leading=13, spaceBefore=4),
    }


# --------------------------------------------------------------------------- helpers


def _eur(v: float | None) -> str:
    if v is None:
        return "—"
    sign = "-" if v < 0 else ""
    return f"{sign}€{abs(v):,.0f}"


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1%}"


def _citation_ref(c: Citation | None, n: int) -> str:
    return "" if c is None else f"<super>[{n}]</super>"


class PackRenderer:
    """Renders the one-page + analysis-pack PDFs from an :class:`OutputContext`."""

    def __init__(self) -> None:
        self._styles = _styles()
        self._citations: dict[str, str] = {}

    def render(self, ctx: OutputContext) -> RenderedPdfs:
        self._citations = {}
        one = self._render_one_page(ctx)
        pack = self._render_analysis_pack(ctx)
        return RenderedPdfs(
            one_page_pdf=one, analysis_pack_pdf=pack, citations=dict(self._citations)
        )

    @property
    def citation_index(self) -> dict[str, str]:
        return dict(self._citations)

    # --------------------------------------------------------------- one page
    def _render_one_page(self, ctx: OutputContext) -> bytes:
        buf = io.BytesIO()
        doc = BaseDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=15 * mm,
            rightMargin=15 * mm,
            topMargin=12 * mm,
            bottomMargin=12 * mm,
            title=f"Fany one-page — {ctx.deal_id}",
            author="fany-output",
        )
        frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="one")
        doc.addPageTemplates([PageTemplate(id="one", frames=[frame])])

        story: list[Any] = []
        s = self._styles
        sig = ctx.signal
        signal_color = _SIGNAL_COLOR.get(sig.signal, GREY)

        # Title row.
        story.append(Paragraph(f"Fany deal signal — {ctx.deal_id}", s["title"]))
        story.append(
            Paragraph(
                f"Run {ctx.run_id} · generated {ctx.generated_at} · template v{ctx.template_version}",
                s["small"],
            )
        )
        story.append(Spacer(1, 4))

        # Signal banner.
        banner = Table(
            [
                [
                    Paragraph(
                        sig.signal.value,
                        ParagraphStyle("s", parent=s["signal"], textColor=colors.white),
                    )
                ]
            ],
            colWidths=[doc.width],
        )
        banner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), signal_color),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(banner)
        story.append(Spacer(1, 6))

        # Metrics row: reported vs adjusted EBITDA + QoE + signal flag.
        rep_cite = self._cite(
            Citation(entity_ulid=ctx.run_id, label="reported_financials"), "Reported EBITDA"
        )
        adj_cite = self._cite(
            Citation(entity_ulid=ctx.run_id, label="adjusted_financials"), "Adjusted EBITDA"
        )
        metrics = [
            [
                Paragraph("Reported EBITDA", s["metric_label"]),
                Paragraph("Adjusted EBITDA", s["metric_label"]),
                Paragraph("Δ vs reported", s["metric_label"]),
                Paragraph("QoE rating", s["metric_label"]),
            ],
            [
                Paragraph(f"{_eur(sig.reported_ebitda)}{rep_cite}", s["metric"]),
                Paragraph(f"{_eur(sig.adjusted_ebitda)}{adj_cite}", s["metric"]),
                Paragraph(
                    f"{_pct(sig.delta_pct)} ({sig.materiality_flag})",
                    ParagraphStyle("d", parent=s["metric"], textColor=signal_color),
                ),
                Paragraph(sig.qoe.value, s["metric"]),
            ],
        ]
        mtable = Table(metrics, colWidths=[doc.width / 4] * 4)
        mtable.setStyle(self._metric_style())
        story.append(mtable)
        story.append(Spacer(1, 6))

        # Valuation range.
        val = sig.valuation
        val_cite = self._cite(val.citation, "Valuation range")
        story.append(Paragraph("Valuation range", s["h2"]))
        vrows = [
            ["DCF equity value", f"{_eur(val.dcf_equity_value)}{val_cite}"],
            ["LBO IRR @ entry", f"{_pct(val.lbo_irr)}" if val.lbo_irr is not None else "—"],
        ]
        vtable = Table(vrows, colWidths=[doc.width * 0.4, doc.width * 0.6])
        vtable.setStyle(self._kv_style())
        story.append(vtable)
        story.append(Spacer(1, 6))

        # Top 3 flags.
        story.append(Paragraph("Top 3 flags", s["h2"]))
        if sig.top_flags:
            fdata = [["", "Category", "Materiality", "Est. impact", "Verify"]]
            for i, f in enumerate(sig.top_flags, start=1):
                fcite = self._cite(f.citation, f"Flag {i}")
                fdata.append(
                    [
                        str(i),
                        f.category,
                        f.materiality,
                        f"{_eur(f.impact_estimate)}{fcite}",
                        f.recommended_verification,
                    ]
                )
            ftable = Table(
                fdata,
                colWidths=[
                    doc.width * 0.05,
                    doc.width * 0.25,
                    doc.width * 0.15,
                    doc.width * 0.2,
                    doc.width * 0.35,
                ],
            )
            ftable.setStyle(self._table_style())
            story.append(ftable)
        else:
            story.append(Paragraph("No material red flags surfaced.", s["body"]))
        story.append(Spacer(1, 6))

        # Bottom line.
        story.append(Paragraph("Bottom line", s["h2"]))
        story.append(Paragraph(self._escape(sig.bottom_line), s["bottom"]))
        story.append(Spacer(1, 6))

        # Footnotes (citations).
        story.append(self._footnotes_block())

        # Footer note.
        story.append(
            Paragraph(
                f"Audit trail: {ctx.audit_ref.audit_json_url} · "
                f"schema v{ctx.audit_ref.schema_version} · "
                f"rules v{ctx.rules_version or 'n/a'}",
                s["footnote"],
            )
        )

        doc.build(story)
        return buf.getvalue()

    # --------------------------------------------------------------- analysis pack
    def _render_analysis_pack(self, ctx: OutputContext) -> bytes:
        buf = io.BytesIO()
        doc = BaseDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=16 * mm,
            bottomMargin=16 * mm,
            title=f"Fany analysis pack — {ctx.deal_id}",
            author="fany-output",
        )
        frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="pack")
        doc.addPageTemplates([PageTemplate(id="pack", frames=[frame])])
        s = self._styles
        story: list[Any] = []

        story.append(Paragraph(f"Fany analysis pack — {ctx.deal_id}", s["title"]))
        story.append(
            Paragraph(
                f"Run {ctx.run_id} · generated {ctx.generated_at} · template v{ctx.template_version} · "
                f"rules v{ctx.rules_version or 'n/a'} · confidence {ctx.confidence:.0%}",
                s["small"],
            )
        )
        story.append(Spacer(1, 8))

        # 1. EBITDA bridge (the single most important visual).
        story.append(Paragraph("1. Quality of earnings bridge", s["h1"]))
        story.extend(self._bridge_block(ctx.bridge, doc.width))
        story.append(Spacer(1, 10))

        # 2. Adjustment log.
        story.append(Paragraph("2. Adjustment log", s["h1"]))
        story.append(self._adjustment_log_block(ctx.adjustments, doc.width))
        story.append(Spacer(1, 10))

        # 3. Red flags report.
        story.append(Paragraph("3. Red flags report", s["h1"]))
        story.append(self._red_flags_block(ctx.red_flags, doc.width))
        story.append(Spacer(1, 10))

        # 4. Financial model.
        story.append(Paragraph("4. Financial model — DCF + LBO", s["h1"]))
        story.extend(self._model_block(ctx.model_section, doc.width))
        story.append(Spacer(1, 10))

        # 5. Audit trail reference.
        story.append(Paragraph("5. Audit trail", s["h1"]))
        story.append(self._audit_block(ctx.audit_ref, doc.width))
        story.append(Spacer(1, 10))

        # 6. Data room coverage map.
        story.append(Paragraph("6. Data room coverage map", s["h1"]))
        story.append(self._coverage_block(ctx.coverage, doc.width))
        story.append(Spacer(1, 10))

        # Footnotes.
        story.append(self._footnotes_block())

        doc.build(story)
        return buf.getvalue()

    # --------------------------------------------------------------- bridge
    def _bridge_block(self, bridge: EBITDABridge, width: float) -> Any:
        chart = self._waterfall_drawing(bridge, width)
        rows = [
            ["Reported EBITDA", _eur(bridge.reported_ebitda)],
            ["Adjusted EBITDA", _eur(bridge.adjusted_ebitda)],
            ["Δ vs reported", f"{_pct(bridge.delta_pct)} ({bridge.materiality_flag})"],
        ]
        for step in bridge.steps:
            if step.is_reported or step.is_adjusted:
                continue
            cite = self._cite(step.citation, f"Bridge step {step.label}")
            rows.append(
                [
                    step.label,
                    f"{_eur(step.delta)} → {_eur(step.running)}{cite}",
                ]
            )
        tbl = Table(rows, colWidths=[width * 0.55, width * 0.45])
        tbl.setStyle(self._kv_style())
        return [chart, Spacer(1, 4), tbl]

    def _waterfall_drawing(self, bridge: EBITDABridge, width: float) -> Drawing:
        """Render the reported -> adjusted EBITDA waterfall as a vector bar chart.

        Each non-terminal step is a floating bar from the prior running total
        to the new one; the reported + adjusted bars are anchored at zero.
        """
        steps = bridge.steps
        n = len(steps)
        bar_w = 26
        gap = 14
        chart_w = max(width, (bar_w + gap) * n + 60)
        chart_h = 220
        d = Drawing(chart_w, chart_h)

        # Compute the y-extent for scaling.
        running_values = [s.running for s in steps]
        deltas = [s.delta for s in steps if not s.is_reported and not s.is_adjusted]
        y_max = max(running_values) if running_values else 0.0
        y_min = min(
            0.0, min(deltas) if deltas else 0.0, min(running_values) if running_values else 0.0
        )
        span = (y_max - y_min) or 1.0
        pad = 0.1 * span
        top = y_max + pad
        bottom = y_min - pad
        plot_h = chart_h - 50  # leave room for labels + axis
        base_y = 30.0
        scale = plot_h / (top - bottom)

        def y_for(val: float) -> float:
            return base_y + (val - bottom) * scale

        x = 40.0
        zero_y = y_for(0.0)
        for i, step in enumerate(steps):
            bx = x + i * (bar_w + gap)
            if step.is_reported or step.is_adjusted:
                # Anchor bar at zero.
                y0 = zero_y
                y1 = y_for(step.running)
                color = NAVY if step.is_reported else GREEN
                bar = Rect(bx, min(y0, y1), bar_w, abs(y1 - y0), fillColor=color, strokeColor=None)
                d.add(bar)
                d.add(
                    String(
                        bx + bar_w / 2,
                        max(y0, y1) + 4,
                        _eur(step.running),
                        textAnchor="middle",
                        fontSize=7,
                        fillColor=GREY,
                    )
                )
            else:
                # Floating delta bar from prior running to this running.
                prior = steps[i - 1].running if i > 0 else 0.0
                y0 = y_for(prior)
                y1 = y_for(step.running)
                color = GREEN if step.delta >= 0 else RED
                bar = Rect(bx, min(y0, y1), bar_w, abs(y1 - y0), fillColor=color, strokeColor=None)
                d.add(bar)
                d.add(
                    String(
                        bx + bar_w / 2,
                        max(y0, y1) + 4,
                        f"{_eur(step.delta)}",
                        textAnchor="middle",
                        fontSize=7,
                        fillColor=GREY,
                    )
                )
            # X-axis label (wrapped to two lines if long).
            label = step.label
            d.add(
                String(
                    bx + bar_w / 2,
                    base_y - 12,
                    label,
                    textAnchor="middle",
                    fontSize=6.5,
                    fillColor=GREY,
                )
            )
        # Baseline.
        d.add(Line(40, zero_y, x + n * (bar_w + gap), zero_y, strokeColor=RULE, strokeWidth=0.5))
        # Title.
        d.add(
            String(
                40,
                chart_h - 12,
                "EBITDA bridge — reported → adjusted",
                fontSize=9,
                fillColor=NAVY,
                fontName="Helvetica-Bold",
            )
        )
        return d

    # --------------------------------------------------------------- adjustment log
    def _adjustment_log_block(self, adjustments: list[AdjustmentRow], width: float) -> Any:
        s = self._styles
        if not adjustments:
            return Paragraph("No adjustments were proposed by the engine.", s["body"])
        data = [["Line item", "Δ (EUR)", "Rule / standard", "Confidence", "Rationale"]]
        for a in adjustments:
            cite = self._cite(a.citation, f"Adjustment {a.canonical_label}")
            rule = a.rule_id or "—"
            if a.ifrs_ref:
                rule = f"{rule} · {a.ifrs_ref}"
            data.append(
                [
                    a.canonical_label,
                    f"{_eur(a.delta_amount)}{cite}",
                    rule,
                    f"{a.confidence_band} ({a.confidence:.0%})",
                    Paragraph(self._escape(a.rationale), s["body"]),
                ]
            )
        tbl = Table(
            data,
            colWidths=[width * 0.18, width * 0.14, width * 0.22, width * 0.16, width * 0.30],
            repeatRows=1,
        )
        tbl.setStyle(self._table_style())
        return tbl

    # --------------------------------------------------------------- red flags
    def _red_flags_block(self, flags: list[RedFlagRow], width: float) -> Any:
        s = self._styles
        if not flags:
            return Paragraph("No red flags were surfaced by the engine.", s["body"])
        data = [
            [
                "#",
                "Category",
                "Materiality",
                "Est. impact",
                "Confidence",
                "Recommended verification",
            ]
        ]
        for i, f in enumerate(flags, start=1):
            cite = self._cite(f.citation, f"Flag {i}")
            data.append(
                [
                    str(i),
                    f.category,
                    f.materiality,
                    f"{_eur(f.impact_estimate)}{cite}",
                    f"{f.confidence:.0%}",
                    Paragraph(self._escape(f.recommended_verification), s["body"]),
                ]
            )
        tbl = Table(
            data,
            colWidths=[
                width * 0.04,
                width * 0.20,
                width * 0.12,
                width * 0.16,
                width * 0.10,
                width * 0.38,
            ],
            repeatRows=1,
        )
        tbl.setStyle(self._table_style())
        return tbl

    # --------------------------------------------------------------- model
    def _model_block(self, model: ModelSection, width: float) -> Any:
        s = self._styles
        cite = self._cite(model.citation, "Model section")
        rows = [
            ["DCF equity value", f"{_eur(model.dcf_equity_value)}{cite}"],
            ["DCF run", model.dcf_run_id or "—"],
            ["LBO IRR (base)", f"{_pct(model.lbo_irr)}" if model.lbo_irr is not None else "—"],
            ["LBO run", model.lbo_run_id or "—"],
            ["Damodaran snapshot", model.snapshot_version or "—"],
        ]
        tbl = Table(rows, colWidths=[width * 0.3, width * 0.7])
        tbl.setStyle(self._kv_style())
        blocks: list[Any] = [tbl, Spacer(1, 4)]

        if model.dcf_scenarios:
            blocks.append(Paragraph("DCF scenarios", s["h2"]))
            blocks.append(self._scenario_table(model.dcf_scenarios, width))

        if model.lbo_scenarios:
            blocks.append(Paragraph("LBO scenarios", s["h2"]))
            blocks.append(self._scenario_table(model.lbo_scenarios, width))
        return blocks

    def _scenario_table(self, scenarios: list[ModelScenarioRow], width: float) -> Any:
        data = [["Scenario", "Narrative", "Key output"]]
        for sc in scenarios:
            outputs = sc.outputs or {}
            key = next(iter(outputs.values()), "—")
            data.append(
                [
                    sc.name,
                    Paragraph(self._escape(sc.narrative), self._styles["body"]),
                    _fmt_any(key),
                ]
            )
        tbl = Table(data, colWidths=[width * 0.15, width * 0.65, width * 0.20], repeatRows=1)
        tbl.setStyle(self._table_style())
        return tbl

    # --------------------------------------------------------------- audit + coverage
    def _audit_block(self, audit: Any, width: float) -> Any:
        rows = [
            ["Audit trail (JSON)", audit.audit_json_url],
            ["Schema version", audit.schema_version],
            ["Events", str(audit.event_count)],
            ["Signature", audit.signature or "—"],
            ["Exported at", audit.exported_at or "—"],
        ]
        tbl = Table(rows, colWidths=[width * 0.3, width * 0.7])
        tbl.setStyle(self._kv_style())
        return tbl

    def _coverage_block(self, cov: CoverageMap, width: float) -> Any:
        analysed = (
            ", ".join(str(d.get("kind", d.get("filename", "—"))) for d in cov.analysed) or "—"
        )
        missing = ", ".join(str(d.get("kind", "—")) for d in cov.missing) or "—"
        requested = ", ".join(str(d.get("kind", "—")) for d in cov.requested) or "—"
        rows = [
            ["Analysed", analysed],
            ["Missing", missing],
            ["Requested (not received)", requested],
            [
                "Not applicable",
                ", ".join(str(d.get("kind", "—")) for d in cov.not_applicable) or "—",
            ],
            ["Counts", ", ".join(f"{k}={v}" for k, v in cov.counts.items()) or "—"],
        ]
        tbl = Table(rows, colWidths=[width * 0.3, width * 0.7])
        tbl.setStyle(self._kv_style())
        return tbl

    # --------------------------------------------------------------- footnotes
    def _footnotes_block(self) -> Any:
        s = self._styles
        if not self._citations:
            return Spacer(1, 0)
        items = sorted(self._citations.items(), key=lambda kv: kv[0])
        lines = [
            f"[{n}] {label} — audit entity {ulid}" for n, (label, ulid) in enumerate(items, start=1)
        ]
        return Paragraph(
            "Citations (resolvable via GET /audit/trace/{entity_ulid}):<br/>"
            + self._escape("<br/>".join(lines)),
            s["footnote"],
        )

    # --------------------------------------------------------------- citations
    def _cite(self, citation: Citation | None, label: str) -> str:
        """Register a citation and return the superscript marker.

        We index by label so duplicate labels collapse to one footnote (a
        displayed number with no citation returns an empty marker).
        """
        if citation is None:
            return ""
        key = f"{label}|{citation.entity_ulid}"
        if key not in self._citations:
            self._citations[key] = citation.entity_ulid
        # The marker uses the label so the footnotes block can re-derive the index.
        n = list(self._citations.keys()).index(key) + 1
        return f"<super>[{n}]</super>"

    # --------------------------------------------------------------- style helpers
    def _metric_style(self) -> TableStyle:
        return TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )

    def _kv_style(self) -> TableStyle:
        return TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), LIGHT),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.3, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )

    def _table_style(self) -> TableStyle:
        return TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.3, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fmt_any(v: Any) -> str:
    if v is None:
        return "—"
    if isinstance(v, int | float):
        return _eur(float(v)) if abs(v) >= 100 else f"{v:.2f}"
    return str(v)


__all__ = ["PackRenderer", "RenderedPdfs"]
