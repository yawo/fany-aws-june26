# AGENTS_10 — Client Portal (React)

> Depends on: `AGENTS_01` (upload API), `AGENTS_05` (run API), `AGENTS_07` (model/sensitivity API), `AGENTS_08` (audit/feedback), `AGENTS_09` (output pack + simulator spec), `AGENTS_00`.
> PRD: "Client-facing portal — React front." Portal hosts the web sensitivity simulator, graph exploration, audit trails; reports themselves stay PDF (AGENTS_09).

## Goal

A React + TypeScript client portal where a PE user uploads documents, triggers a deal run,
views the one-page + analysis pack PDFs, explores the knowledge graph, runs the sensitivity
simulator, and submits feedback into the rules loop.

## Scope

**In**
- `portal/` React + TypeScript (Vite), with:
  - Auth (OIDC or email magic-link; pick the simpler for v1, justify in `docs/portal_auth.md`). Deal + client scoping enforced server-side.
  - Upload UI (drag-drop, progress, idempotency feedback) → AGENTS_01.
  - Deal workspace: status of run (AGENTS_05), list of documents, one-page + analysis pack PDFs (AGENTS_09), Excel download (AGENTS_07).
  - **Data room checklist UI**: analyst can view and edit the expected document checklist for a deal (create/missing/request) via BFF → AGENTS_01 `POST /documents/{deal_id}/checklist` and `PATCH .../checklist/{type}`.
  - Knowledge-graph explorer: query FalkorDB via a thin BFF endpoint (server-side, never expose DB creds); render nodes/edges (e.g. react-flow or cytoscape).
  - Sensitivity simulator: embedded spreadsheet-like UI calling AGENTS_07 model API; live recompute on assumption change.
  - Red-flags view: ranked list with verification steps + a "confirm/reject/modify" feedback action → AGENTS_08 `/feedback`.
  - Audit trail browser: paginated events + per-entity trace (AGENTS_08).
  - Responsive, accessible (WCAG AA), no design-system bloat — Tailwind is acceptable.
- BFF: a thin Node/TS or python gateway that proxies authenticated calls to internal services (no direct service exposure to browser).

**Out**
- PDF generation (AGENTS_09).
- Model computation (AGENTS_07).
- Graph schema (AGENTS_02).

## Dependencies

- All service APIs (contracts from AGENTS_01/02/05/07/08/09).
- `AGENTS_00` for auth/secret conventions.
- `AGENTS_02` for graph read API (`GET /graph/query`) — used by BFF for knowledge-graph explorer.

## Contracts you publish

- BFF OpenAPI for browser-facing endpoints (auth-aware wrappers around internal services).

## Implementation notes

- Reports are PDFs (PRD) — portal links to them, does not re-render them.
- Sensitivity simulator must debounce calls; show model version + assumption sources.
- All API keys server-side; browser only ever sees short-lived BFF tokens.
- Keep bundle lean; no heavyweight UI frameworks. Prefer headless components.

## Success criteria

- A user can upload a PDF, start a run, and see run status update (polling or websocket) to completion.
- One-page + analysis pack PDFs open in-portal; Excel downloads.
- Graph explorer renders a fixture deal's entities + edges and lets a user click a node to see provenance (AGENTS_08 trace).
- Sensitivity simulator: change WACC/growth → equity value updates within 1s on a fixture.
- Feedback action on a flag reaches AGENTS_08 and is reflected in the audit trail.
- Lighthouse: performance ≥80, accessibility ≥90 on the workspace page.
- Auth enforced: unauthenticated requests to BFF return 401; cross-deal access returns 403.

## Tests

- `portal/src/**` unit tests (Vitest) for key components (upload, simulator, feedback form, graph explorer mock).
- `tests/portal/test_bff_auth.py`: 401 without token; 403 cross-deal.
- `tests/portal/test_upload_e2e.py` (Playwright, gated by `REQUIRES_PORTAL=1`): upload → run → PDF visible.
- `tests/portal/test_simulator.py`: assumption change → recomputed value.
- `tests/portal/test_feedback.py`: submit → appears in audit trail.
- `tests/portal/test_checklist_ui.py`: analyst marks document type as "requested" in portal → reflected in AGENTS_01 coverage endpoint.

## Definition of done

Portal uploads, runs, displays PDFs + Excel, explores the graph, runs the simulator, and submits feedback — all behind auth, with the success criteria green.
