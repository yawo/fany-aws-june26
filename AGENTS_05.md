# AGENTS_05 — Agent Harness & Router (Layer 3)

> Depends on: `AGENTS_00`, `AGENTS_03` (graph entities), `AGENTS_04` (rules).
> PRD decision: Build & own (Category 1). Harness = deer-flow; specialist agents = LangGraph. "Subagents do NOT have dedicated docker."

## Goal

Stand up the multi-agent harness using deer-flow (https://github.com/bytedance/deer-flow) as
the orchestration layer, with a LangGraph router that dispatches documents/entities to
specialist agents (AGENTS_06), manages shared state across the pipeline, and aggregates
confidence. This agent owns the harness + router + state machine + confidence aggregation;
AGENTS_06 owns the individual specialist agent logic.

## Scope

**In**
- `services/agents/harness/`:
  - deer-flow integration: pin the harness, configure it to run in-process (no per-subagent docker), wire its state backend to Redis (from AGENTS_00).
  - A `Run` abstraction: `POST /agents/run?deal_id=...` starts a pipeline; `GET /agents/runs/{id}` returns state.
- LangGraph router (`services/agents/router/`):
  - Graph nodes: `plan` (decide which specialists are needed per statement/entity), `dispatch` (fan-out), `collect` (fan-in), `aggregate_confidence`, `finalise` (produce adjusted-financials contract).
  - State schema: per-deal, persisted, resumable; includes the partial outputs of each specialist.
- Confidence aggregation: weighted combination of per-agent confidence + rule confidence (from AGENTS_04) + data-quality signals. Define the formula in `docs/confidence_model.md`.
- The **adjusted-financials contract** (`AdjustedFinancials` in `packages/fany-config`): `{reported, adjustments[], adjusted, flags[], confidence, rule_versions[]}` — this agent owns the contract definition and the `finalise` node that aggregates specialist outputs into it. Published so AGENTS_07/09 import it. AGENTS_06 specialists produce intermediate `AgentResult` objects; they do NOT produce `AdjustedFinancials` directly.
- Subagent interface: define the `SpecialistAgent` protocol (input: graph slice + rule outputs; output: `{adjustments[], flags[], confidence, rationale}`) that AGENTS_06 implements.
- No business logic in specialists — only the contract + routing.

**Out**
- Specialist agent implementations (AGENTS_06).
- Audit trail writing internals (AGENTS_08) — but the harness emits audit events to a bus AGENTS_08 consumes.

## Dependencies

- `AGENTS_00` (deer-flow image/config, Redis, LLM, obs).
- `AGENTS_03` (graph entities to route).
- `AGENTS_04` (rule outputs to feed specialists).
- Contract with AGENTS_06: the `SpecialistAgent` protocol.

## Contracts you publish

- `SpecialistAgent` protocol (python ABC/Protocol) + input/output dataclasses.
- Adjusted-financials contract in `packages/fany-config` (`AdjustedFinancials`).
- `POST /agents/run` + `GET /agents/runs/{id}` OpenAPI.
- Audit event envelope emitted on every state transition (consumed by AGENTS_08).

## Implementation notes

- deer-flow is the orchestrator; LangGraph models the router graph; do not duplicate orchestration.
- Subagents run as python objects within the harness process — never spawn docker.
- Confidence aggregation must be explainable (per-component weights in the audit trail) — EU AI Act posture.
- Failures of a single specialist must not crash the run; mark partial + lower overall confidence.

## Success criteria

- `POST /agents/run?deal_id=<fixture>` completes with a final `AdjustedFinancials` (adjustments may be empty if no specialists are registered, but structure is valid).
- Routing selects the correct specialist stubs given statement types (test with stub agents).
- A specialist failing returns the run as `partial` with reduced confidence, not an error.
- State is resumable: restart harness mid-run → continues from checkpoint.
- Every state transition produces an audit event on the bus.

## Tests

- `tests/agents/test_router.py`: given a BS entity → routes to balance-sheet specialist stub; P&L → expense/revenue specialists.
- `tests/agents/test_aggregation.py`: two stub agents with confidences 0.8/0.6 → aggregated confidence per documented formula.
- `tests/agents/test_partial_failure.py`: one stub raises → run status `partial`, confidence reduced.
- `tests/agents/test_resumability.py`: kill → restart → completes, no duplicate adjustments.
- `tests/agents/test_contract.py`: `AdjustedFinancials` serialises/deserialises and is importable from `fany_config`. Specialists produce `AgentResult`; harness aggregates into `AdjustedFinancials`.

**Chaos/resilience tests**
- `tests/agents/test_chaos_resumability.py` (gated by `REQUIRES_CHAOS=1`): harness run is killed mid-execution (SIGTERM to container), then restarted. Asserts: run resumes from checkpoint; no duplicate adjustments/flags in final output; audit trail is contiguous. Uses `testinfra` or `docker` SDK for chaos injection.

## Definition of done

Harness runs deer-flow in-process, router dispatches to stub specialists, state persists + resumes, confidence model documented, adjusted-financials contract published in `packages/fany-config` (specialists produce `AgentResult`; harness `finalise` node aggregates into `AdjustedFinancials`).
