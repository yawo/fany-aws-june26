# AGENTS_09 — Output Layer (One-Page + Analysis Pack + EBITDA Bridge)

> Depends on: `AGENTS_06` (adjusted financials, flags), `AGENTS_07` (models), `AGENTS_08` (audit trail for the "audit trail" section), `AGENTS_00`.
> PRD decision: Layers 1 & 2 are PDF only (not a web dashboard). Excel export mandatory. Audit trail is JSON (AGENTS_08). Build sequence per PRD §"Build sequence for the output layer".

## Goal

Render the three output layers from a deal run: the one-page deal signal (60 seconds), the
analysis pack (20–40 pages) with the EBITDA bridge waterfall, and embed the JSON audit trail
reference. Produce investment-grade, McKinsey-clarity PDFs and an Excel export of the financial model.

## Scope

**In** — follow PRD build sequence:

1. **Adjustment log** (PDF section + JSON): each line item — what was found, why adjusted, CFI rule/standard, confidence.
2. **EBITDA bridge waterfall**: reported → adjusted EBITDA, each step a labelled adjustment. "Single most important visual."
3. **One-page deal signal** (PDF): investment signal (Proceed/Caution/Do not proceed), reported vs adjusted EBITDA + delta% + materiality flag, QoE rating, valuation range, top-3 flags, 3-sentence bottom line.
4. **Red flags report**: ranked by materiality, each with financial impact, confidence, recommended verification.
5. **DCF + LBO model output** (section): three scenarios + narrative.
6. **Audit trail reference**: links to AGENTS_08 JSON export.
7. **Data room coverage map**: documents analysed/missing/requested — rendered by calling `GET /documents/{deal_id}/coverage` (AGENTS_01 checklist API).
8. Web sensitivity simulator (embedded spreadsheet) — surfaced via AGENTS_10 portal; this agent provides the model API + an embeddable spec.

- `services/output/`:
  - PDF generation (WeasyPrint or ReportLab — pick one, justify in `docs/output_stack.md`).
  - Charting for waterfall (matplotlib or plotly static export).
  - Excel export delegation to AGENTS_07's endpoint (embed link in pack).
  - `POST /output/pack?deal_id=...` → returns one-page PDF + analysis pack PDF + audit JSON ref.
  - Templating with versioned templates under `services/output/templates/`.

**Out**
- Portal UI (AGENTS_10) — this agent provides APIs + embeddable assets.
- Model computation (AGENTS_07).

## Dependencies

- `AGENTS_06` adjusted financials + flags.
- `AGENTS_07` model results + Excel.
- `AGENTS_08` audit export + provenance for citations.
- `AGENTS_00` obs/config.

## Contracts you publish

- `POST /output/pack` response: `{one_page_pdf_url, analysis_pack_pdf_url, audit_json_url, excel_url, generated_at, template_version}`.
- Embeddable sensitivity-simulator spec (consumed by AGENTS_10).

## Implementation notes

- PDF-only for L1/L2 (PRD) — no dashboard here; the portal (AGENTS_10) hosts the simulator + explorer, not the report.
- Every number in the PDF must be citeable to an audit trail entity (render footnote-style refs).
- One-page must be genuinely one page (A4/Letter); enforce in tests.
- Materiality threshold configurable per deal (env/default).
- Templates versioned; the version appears in output metadata (audit posture).

## Success criteria

- `POST /output/pack` on a fixture deal produces two valid PDFs + a JSON audit URL.
- One-page PDF is exactly one page and contains all PRD one-page elements.
- EBITDA bridge waterfall renders reported → adjusted with ≥1 labelled step.
- Red flags ranked by materiality; each has impact + confidence + verification step.
- Every displayed number has a citation resolvable via AGENTS_08 trace.
- Excel export link resolves to a valid `.xlsx`.

## Tests

- `tests/output/test_one_page.py`: renders, exactly one page, contains signal + EBITDA + top-3 flags + bottom line.
- `tests/output/test_bridge.py`: waterfall has expected steps; reported→adjusted math correct.
- `tests/output/test_adjustment_log.py`: each entry has rule/standard + confidence.
- `tests/output/test_red_flags.py`: sorted by materiality; verification steps present.
- `tests/output/test_citations.py`: every number citation resolves via `/audit/trace`.
- `tests/output/test_pack_endpoints.py`: `POST /output/pack` returns all URLs; PDFs open.
- `tests/output/test_coverage_map.py`: coverage map section lists analysed, missing, and requested-but-not-received documents from AGENTS_01 checklist.

## Definition of done

One-page + analysis pack PDFs render from a fixture deal with full citations, EBITDA bridge, ranked red flags, model section, and audit-trail link — meeting the PRD output build sequence items 1–6.

**EU AI Act evidence artifacts (for AGENTS_11 compliance pack):**
- `docs/output/citations.md`: documents how every number in PDF is citeable to audit trail entity.
- PDF metadata includes `template_version`, `rules_version`, `generated_at` (record-keeping Art. 12).
