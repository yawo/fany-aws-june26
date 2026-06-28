# Fany — Output stack decision (AGENTS_09)

> Living document. Records the stack choice for the output layer (PRD Layer 1
> one-page + Layer 2 analysis pack) and the rationale a senior engineer would
> accept on review.

## Decision

**ReportLab** for PDF generation + vector charting; **pypdf** for the
one-page-count assertion in tests. Rejected: WeasyPrint, matplotlib, plotly.

## Rationale

### ReportLab over WeasyPrint

WeasyPrint produces beautiful, CSS-driven PDFs and would be the natural pick
for a content-heavy report. We rejected it for three reasons:

1. **System dependencies.** WeasyPrint pulls in cairo, pango, and gdk-pixbuf
   via shared libraries. Each adds surface area to the docker image and a
   potential build-time failure on ARM/CI runners. ReportLab is pure Python
   with no system libraries beyond what `python:3.12-slim` already ships.
2. **Hermetic test path.** The AGENTS_09 success criteria demand that
   `POST /output/pack` on a fixture deal produces two valid PDFs with
   byte-stable structure. ReportLab renders deterministically in-process with
   no fontconfig/cairo cache, so the hermetic test path is trivial.
   WeasyPrint's font discovery depends on the host fontconfig state, which
   makes byte-stable rendering flaky across CI images.
3. **Vector charting is first-class.** The EBITDA bridge is "the single most
   important visual in the entire output" (PRD). ReportLab's `reportlab.graphics`
   module renders the waterfall as crisp vector bars + labels with no extra
   dependency; WeasyPrint would require an external SVG/charting library and
   a rasterisation step for the same fidelity.

The tradeoff is that ReportLab's layout API is lower-level than CSS. For a
fixed-structure investment-grade report (six fixed sections, one-page signal)
that is acceptable: the layout is deterministic and owned, not a CSS
negotiation with a browser engine.

### ReportLab graphics over matplotlib / plotly for the bridge

The bridge is a small, labelled waterfall (reported → N adjustments → adjusted).
matplotlib is a scientific plotting library that would add ~30MB of numpy +
mpl deps and a rasterisation step for a chart with ~6 bars. plotly static
export pulls in kaleido (a headless Chromium) — far too heavy for a PDF
section. ReportLab renders the waterfall as native vector shapes in the same
pass as the rest of the PDF, which is the right tool for a 6-bar labelled
chart in a document.

### pypdf for the one-page assertion

PRD: "One-page must be genuinely one page (A4/Letter); enforce in tests."
`pypdf` is already an ingestion dependency (`pypdf>=5,<6`); reusing it for the
page-count + text-extraction assertions adds no new dependency. It is pure
Python and deterministic.

## Layout

```
services/output/
  src/fany_output/
    contracts.py          # OutputContext, EBITDABridge, DealSignal, citations.
    pack_service.py        # assembles a context from the 4 upstream inputs.
    render/renderer.py     # ReportLab one-page + analysis-pack renderer.
    api/app.py            # FastAPI: POST /output/pack, simulator, downloads.
    templates/            # versioned template assets (future: per-deal skins).
  pyproject.toml          # fany-output workspace member.
```

Templates are versioned (`TEMPLATE_VERSION` in `contracts.py`); the version
appears in the PDF metadata + the `POST /output/pack` response (AGENTS_09
audit posture + EU AI Act Art. 12 record-keeping).

## Citations

Every numeric value rendered carries a footnote-style citation to an audit
entity ULID. The renderer returns a `citation_index` mapping
`label -> entity_ulid`; the citations test asserts each is non-empty and that
the footnotes section renders. Live resolution is `GET /audit/trace/{entity_ulid}`
(AGENTS_08), exercised end-to-end in the AGENTS_11 Wirecard run.
