# AGENTS_06 — Specialist Accounting Agents (Layer 3)

> Depends on: `AGENTS_05` (harness + `SpecialistAgent` protocol + adjusted-financials contract), `AGENTS_03` (graph), `AGENTS_04` (rules).
> PRD decision: Build & own (Category 1). "The crown jewel." Five specialist agents.

## Goal

Implement the five PRD-mandated specialist accounting agents as `SpecialistAgent`
implementations that run inside the AGENTS_05 harness. Each consumes a graph slice + rule
outputs and returns `AgentResult {adjustments[], flags[], confidence, rationale}` (intermediate
output, NOT the final `AdjustedFinancials`). AGENTS_05's `finalise` node aggregates all
`AgentResult`s into the canonical `AdjustedFinancials` contract.

## Scope

**In** — the five agents (PRD Layer 3 table):

| Agent | File | Detection focus |
| :-- | :-- | :-- |
| Revenue recognition | `services/agents/specialists/revenue.py` | booking policies, milestone billing, channel stuffing, related-party revenues |
| Expense normalisation | `services/agents/specialists/expense.py` | one-off items, D&A policy, lease capitalisation (IFRS 16), R&D cap vs exp |
| Working capital | `services/agents/specialists/working_capital.py` | DSO/DIO/DPO trends, factoring detection, covenant manipulation |
| Balance sheet quality | `services/agents/specialists/balance_sheet.py` | goodwill impairment signals, asset valuation, off-balance-sheet exposures |
| Management integrity | `services/agents/specialists/management.py` | narrative vs numbers consistency, auditor change signals, related-party flags |

Each agent:
- Implements `SpecialistAgent` protocol from AGENTS_05.
- Uses `fany_llm` with the PRD routing strategy: `fast_extract` for structured pulls, `judgment` for anomaly detection, `critical_flag` only for highest-stakes flags.
- Cites graph entity ULIDs + source quotes in every adjustment/flag rationale.
- Emits audit events via the harness bus (AGENTS_08 consumes).
- Is deterministic given fixed inputs + a seeded LLM (where LLM is used, record prompt+response hash for reproducibility).

**Out**
- Harness/router (AGENTS_05).
- Rules (AGENTS_04) — agents consume rules, they don't define them.
- Output rendering (AGENTS_09).

## Dependencies

- `AGENTS_05` protocol + state.
- `AGENTS_03` graph reads.
- `AGENTS_04` rule outputs.
- `AGENTS_00` LLM router.

## Contracts you publish

- Each agent's `AgentResult` conforming to the protocol: `{agent_name, adjustments[], flags[], confidence, rationale}`.
- Per-agent detection catalogue in `docs/agents/<name>.md` (what signals it looks for, references to IFRS/CFI).

## Implementation notes

- Prefer rule-driven detection (from AGENTS_04) over free-form LLM judgment; use LLM to reason about evidence already linked by AGENTS_03.
- Working-capital agent computes DSO/DIO/DPO from the graph; flag trend reversals + factoring from disclosures.
- Management integrity agent cross-checks MD&A narrative numbers against reported numbers using edges from AGENTS_03's linker.
- Every flag includes `recommended_verification` (a concrete next step for the human analyst — PRD red-flags report requirement).

## Success criteria

- All five agents register with the harness and a full fixture-deal run produces ≥1 adjustment or flag from each.
- Revenue agent flags related-party revenue concentration on a Wirecard-style fixture.
- Expense agent adds back a one-off expense with IFRS ref + confidence.
- Working-capital agent computes DSO trend and flags a sharp deterioration.
- Balance-sheet agent flags a goodwill impairment signal.
- Management-integrity agent flags a narrative vs numbers inconsistency.
- Every adjustment/flag carries `source_refs[]` with verbatim quotes.
- Reproducible: same inputs + same LLM seed → same outputs (within documented nondeterminism tolerance; record where nondeterministic).

## Tests

- `tests/agents/test_revenue_agent.py`: related-party fixture → flag.
- `tests/agents/test_expense_agent.py`: one-off fixture → add-back adjustment.
- `tests/agents/test_working_capital_agent.py`: DSO trend fixture → flag; factoring disclosure → flag.
- `tests/agents/test_balance_sheet_agent.py`: goodwill fixture → flag.
- `tests/agents/test_management_agent.py`: narrative/numbers mismatch fixture → flag.
- `tests/agents/test_provenance.py`: every output has non-empty `source_refs`.
- `tests/agents/test_routing.py` (integration with AGENTS_05): full run dispatches to all five; each produces `AgentResult`; AGENTS_05 aggregates into `AdjustedFinancials` per the contract in `packages/fany-config`.

## Definition of done

Five specialists registered, each producing evidence-backed `AgentResult` on fixtures, integrated into the harness which produces a valid `AdjustedFinancials` (AGENTS_05 aggregates), detection catalogues documented.

**EU AI Act evidence artifacts (for AGENTS_11 compliance pack):**
- `docs/agents/confidence_levels.md`: documents confidence calculation per agent, what signals affect confidence, and non-determinism tolerance.
- Each flag includes `recommended_verification` (human oversight per Art. 14).
