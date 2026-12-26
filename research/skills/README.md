# Due-diligence skill playbooks — integration inventory

Canonical inventory for the five playbooks integrated by
[`DD_SKILL_PLAN.md`](../../DD_SKILL_PLAN.md) (Milestone 0). Each playbook has
exactly one canonical source directory below; the historical duplicate
`research/initial/duediligence/SKILL.md` was removed in commit `a9116ff`.
Runtime code must resolve skills through the workstream catalog
(`services/agents/src/fany_agents/diligence/catalog.py`, Milestone 3), never
by globbing this directory or loading markdown as unrestricted prompts.
A resolver that finds two skills with the same `name:` must fail closed.

| Workstream ID | Skill ID (`name:`) | Source | Version | Owner scope | Runtime status |
| --- | --- | --- | --- | --- | --- |
| `data_room` | `data-room-ingestion` | `research/skills/data-room-ingestion/SKILL.md` | 0.1.0 | Ingestion/readiness | `reference_only` → readiness assessment (M3), inventory/reconciliation (M6–M7) |
| `financial_dd` | `financial-due-diligence` | `research/skills/financial-due-diligence/SKILL.md` | 0.1.0 | FDD findings | `reference_only` → finding register (M4) |
| `commercial_dd` | `commercial-due-diligence` | `research/skills/commercial-due-diligence/SKILL.md` | 0.1.0 | Commercial case | `reference_only`; reported `skipped`/`not_enabled_in_phase` until M10 |
| `lbo_review` | `lbo-modeling` | `research/skills/lbo-modeling/SKILL.md` | 0.1.0 | Model review | `reference_only`; reported `skipped`/`not_enabled_in_phase` until M9 |
| `spa_review` | `spa-financial-mechanics` | `research/skills/spa-financial-mechanics/SKILL.md` | 0.1.0 | SPA mechanics for counsel | `reference_only`; reported `skipped`/`not_enabled_in_phase` until M11 |

## Prerequisites, inputs, outputs

- **data-room-ingestion** — prerequisites: uploaded data-room files.
  Inputs: trial balances, ledgers, management/audited accounts, ageing,
  debt/cash schedules (PDF/Excel). Outputs: normalized dataset with
  provenance, tie-out checks, exceptions log, reliability verdict.
- **financial-due-diligence** — prerequisites: extracted financials
  (data-room readiness known). Inputs: adjusted financials, adjustments,
  flags, engagement context (perspective, currency, periods, materiality).
  Outputs: QoE/EBITDA bridge findings, net-debt/NWC items, red-flag
  register, price/SPA mapping — as sourced `DiligenceFinding` records.
- **commercial-due-diligence** — prerequisites: revenue/plan data,
  code-name confidentiality setup. Inputs: plan drivers, market evidence
  (S1–S4 graded), customer evidence. Outputs: evidence-graded commercial
  case feeding FDD/LBO.
- **lbo-modeling** — prerequisites: reviewed adjusted EBITDA, net debt,
  NWC, capex. Inputs: diligence outputs with provenance, sponsor/lender
  assumptions (labelled). Outputs: LBO model, integrity checks,
  sensitivities. Calculation stays in the existing models service.
- **spa-financial-mechanics** — prerequisites: accepted/reviewed FDD
  findings, side, jurisdiction, price mechanism, SPA/term-sheet refs.
  Outputs: counsel-facing issue/protection register. Not legal advice.

## Confidentiality and external-research boundaries

- Data-room contents and target identity are confidential (NDA). Never send
  them to external search providers or unapproved tools; external research
  uses the project code name only.
- Raw files are immutable evidence; work on copies/derived artifacts.
- Deterministic code computes all financial arithmetic. Playbooks guide
  classification and synthesis; they never change calculated values.
- Unavailable data yields open items / `not_assessed`, never plausible fills.

## Current endpoint and service flow (baseline, 1d3ab93)

```text
Portal BFF  POST /bff/agents/run        (deal ACL, settings defaults merged)
  -> Agents POST /agents/run            (screening|full mode, billing policy)
       -> ingestion/graph/rules inputs resolved (graph slice, rule outputs)
       -> agent router specialists      (revenue/expense/WC/BS/management)
       -> AdjustedFinancials            (canonical, fany_config)
       -> models (DCF/LBO) / output (PDF/Excel/report) / audit trail
```

Diligence (Milestones 1–4) is an additive `diligence` request object on the
same run: context snapshot + workstream stages + FDD finding register
persisted in `RunState`, without changing `screening`/`full` semantics.
Baseline test evidence is recorded in `DD_SKILL_PLAN_CHECKLIST.md`.
