# AGENTS_11 — Wirecard Demo & End-to-End Compliance

> Depends on: ALL prior agents.
> PRD: Wirecard AG 2016–2018 is the primary demo/validation case. The demo must surface the anomalies human analysts missed. EU AI Act compliance is a stated moat (Session 3, Moat 4).

## Goal

Assemble the Wirecard dataset, run the full Fany stack end-to-end, prove the system surfaces
the PRD red flags, and assemble the EU AI Act compliance evidence pack. This is the single
source of truth for "done" per `PLAN.md §7`.

## Scope

**In**
- Dataset acquisition (`data/datasets/wirecard/`):
  - Wirecard AG annual reports 2016, 2017, 2018 (publicly available PDFs).
  - At least one external contradicting signal (press/short-seller report) for the `CONTRADICTS` linker test.
  - A manifest with sources + licence notes (public filings).
- End-to-end pipeline (`tests/e2e/test_wirecard.py`):
  1. Upload filings (AGENTS_01).
  2. Extract + link (AGENTS_03).
  3. Normalise to IFRS (AGENTS_02).
  4. Fire rules (AGENTS_04).
  5. Run specialist agents (AGENTS_05/06).
  6. Build adjusted financials → DCF/LBO (AGENTS_07).
  7. Emit audit trail + anonymised views (AGENTS_08).
  8. Render one-page + analysis pack (AGENTS_09).
  9. View in portal (AGENTS_10) — manual or Playwright smoke.
- PRD red-flag coverage — assert ≥3 of these 4 are surfaced:
  - Related-party transaction anomalies in merchant acquiring.
  - Revenue recognition inconsistencies (reported growth vs cash flow).
  - Third-party acquirer balance-sheet exposure under-disclosed.
  - Auditor footnote language deviating from standard confirmatory phrasing.
- EU AI Act compliance evidence pack (`docs/compliance/eu_ai_act.md`):
  - Audit trail exists + is versioned (AGENTS_08).
  - Confidence levels on every adjustment (AGENTS_04/06).
  - Versioned rules engine (AGENTS_04).
  - Presidio anonymisation in place (AGENTS_08).
  - Explainability: every output number traceable to source (AGENTS_08/09).
  - Human-in-the-loop feedback pathway (AGENTS_08→04).
  - Note: a formal legal opinion is out of scope; this is the engineering evidence a lawyer would rely on.
- Demo script `docs/demo/wirecard_demo.md` for sales use.

**Out**
- New features beyond wiring the existing services.
- Legal opinion (called out as future work).

## Dependencies

- All agents' contracts. Coordinate: if an upstream contract is missing, file the gap to the owning agent (do not work around silently).

## Implementation notes

- The E2E test is the release gate; it must run against real containers (`REQUIRES_INFRA=1`).
- Keep the dataset size reasonable for CI (subset pages if needed, but keep the red-flag-bearing sections).
- Record a golden output snapshot of the one-page PDF + adjusted financials for regression.
- Compliance pack should cite, per requirement, the agent + artifact that satisfies it.

## Success criteria

- `tests/e2e/test_wirecard.py` passes: full pipeline run produces a valid `AdjustedFinancials`, ≥3 of 4 PRD red flags surfaced, one-page + analysis pack PDFs generated, audit trail export JSON valid.
- Golden snapshot regression: re-run produces structurally equivalent output (allow LLM-nondeterminism tolerance, documented).
- `docs/compliance/eu_ai_act.md` maps each EU AI Act high-risk requirement to a concrete artifact.
- `docs/demo/wirecard_demo.md` walks a PE MD through the 60-second one-page + drill-down.
- `docker compose up` then `make e2e` is the one-command proof.

## Tests

- `tests/e2e/test_wirecard.py` (the gate).
- `tests/e2e/test_red_flags.py`: asserts each expected red flag category appears with confidence + verification step.
- `tests/e2e/test_audit_completeness.py`: every adjustment/flag/model assumption has a traceable source.
- `tests/e2e/test_compliance_pack.py`: compliance doc references existing artifacts (link checker).
- `tests/e2e/test_golden_snapshot.py`: one-page PDF text + adjusted-financials JSON within tolerance of golden.
- `tests/e2e/test_presidio_integration.py` (gated by `REQUIRES_AGENTS_08=1`): full pipeline with `PRESIDIO_ENABLED=true`, asserts PII redacted in audit trail and LLM calls.

## Definition of done

Wirecard run end-to-end green, ≥3/4 PRD red flags surfaced, full audit trail, PDFs rendered, compliance evidence pack assembled, one-command `make e2e` reproduces it. This satisfies `PLAN.md` M9 — the project's definition of done.
