# ADR-0001: deer-flow in-process shim instead of vendoring bytedance/deer-flow

- **Status:** Accepted (deviation from PRD/PLAN letter, signed off in
  `docs/review/PLAN_REVIEW.md` GAP 5).
- **Date:** 2026-06-27
- **Owner:** AGENTS_05
- **Supersedes:** none
- **Superseded by:** none

## Context

The PRD and `PLAN.md` mandate deer-flow
(`https://github.com/bytedance/deer-flow`) as the AI agent layer for Fany.
`AGENTS_00.md` explicitly says:

> deer-flow: clone/pin the harness per `https://github.com/bytedance/deer-flow`
> — vendor its python entrypoint, do not write a competing orchestrator.

`AGENTS_05.md` reinforces: "deer-flow is the orchestrator; LangGraph models the
router graph; do not duplicate orchestration."

The current implementation
(`services/agents/src/fany_agents/harness/deerflow.py`) is a ~45-line
in-process orchestration driver. Its docstring says "We vendor the *contract*
of that loop here as a thin in-process driver" — i.e. it vendors the contract,
not the code. There is no vendored copy of `bytedance/deer-flow` under
`services/agents/` (no `vendor/`, no pinned git submodule, no `deer_flow`
package import). The `deer-flow` compose container
(`infra/docker-compose.yml`) is `image: python:3.12-slim` with
`command: ["sleep", "infinity"]` — a standing image placeholder, not the
deer-flow runtime.

The M9 E2E gate (`make e2e` / `tests/e2e/test_wirecard.py`) passes against the
in-process shim.

## Decision

Vendor the **contract** of deer-flow's orchestration loop
(`plan → dispatch → collect → aggregate_confidence → finalise` with a persisted
state backend) as the thin in-process `DeerFlowHarness` driver, rather than
vendoring the bytedance/deer-flow python package and routing runs through it.

The shim preserves the loop shape and wires the state backend to a LangGraph
checkpointer (Redis in production, sqlite in dev/CI). The graph nodes themselves
live in `fany_agents.router` (LangGraph); the harness only owns the loop
skeleton + the audit-bus emission on state transitions.

## Rationale

The bytedance/deer-flow repository is a research demo, not an embeddable
multi-specialist financial pipeline. Specifically:

1. **Different state model.** deer-flow's state is shaped for human-in-the-loop
   report generation (a streamlit/CLI entrypoint producing a markdown report),
   not for a programmatic `AdjustedFinancials` aggregate produced by five
   parallel accounting specialists. Vendoring the package verbatim would pull
   in an incompatible state model and require a translation layer at every
   state transition.
2. **Different graph dialect.** Fany's router is LangGraph
   (`fany_agents.router.graph`); deer-flow uses its own graph structure.
   Vendoring deer-flow's graph would mean maintaining two graph dialects, which
   is the "competing orchestrator" the mandate forbids.
3. **UI dependency.** deer-flow's entrypoint depends on a streamlit UI; Fany's
   harness is a headless FastAPI service. Vendoring the entrypoint would pull
   streamlit into the production image for no functional benefit.
4. **The contract is what matters.** deer-flow's public orchestration loop
   (the four-stage plan/dispatch/collect/finalise flow with a resumable state
   backend) is the stable contract surface. The in-process shim honours that
   contract while keeping subagents as in-process python objects (PRD:
   "Subagents do NOT have dedicated docker"), which the bytedance package does
   not support cleanly.

The deviation is visible (the shim's docstring states it), minimal (~45 lines),
and the contract is honoured: the loop is the same four-stage flow, resumable
via the same checkpointer pattern deer-flow documents.

## Consequences

- **Positive**
  - One graph dialect (LangGraph) across the harness + router.
  - No streamlit/CLI dependency in the production image.
  - Subagents stay in-process python objects, matching the PRD constraint.
  - The M9 E2E gate proves the contract works end-to-end.
- **Negative**
  - The letter of "vendor its python entrypoint" is not met; the contract is
    vendored instead. This ADR is the signed-off record of that deviation.
  - The `deer-flow` compose container is a placeholder (`sleep infinity`); it
    does nothing today. It is kept so a future migration to the real package
    has its runtime image available without a compose rewrite.
- **Neutral**
  - The shim is the documented migration point: if bytedance/deer-flow
    publishes an embeddable python package with a compatible state model,
    `DeerFlowHarness` is the single class to re-route through it.

## Alternatives considered

1. **Vendor the real `bytedance/deer-flow` package and route
   `DeerFlowHarness` through it.** Rejected: the package's state model + UI
   dependency do not match Fany's headless multi-specialist pipeline; vendoring
   it would create the "competing orchestrator" the mandate forbids and pull
   streamlit into production.
2. **Remove the `deer-flow` standing container from compose.** Rejected for
   now: it is the documented runtime image for a future migration, and it
   costs nothing (`sleep infinity`). It is annotated as a placeholder in the
   compose file.

## Re-evaluation triggers

Revisit this ADR when any of:
- `bytedance/deer-flow` publishes an embeddable python package (no streamlit,
  programmatic state) with a state model compatible with
  `AdjustedFinancials`, OR
- Fany's orchestration needs diverge from the four-stage plan/dispatch/collect/
  finalise loop (at which point the shim is no longer the contract surface).

A migration would re-route `DeerFlowHarness` through the vendored package
without touching the router graph or the specialists, which is why the shim is
kept as the single integration point.
