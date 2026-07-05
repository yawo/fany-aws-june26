# User Memory

## Technical Defaults

- Default model: Fable 5.

## Preferences

- Prefers working directly on the main branch (named `master` in this repo), merging feature branches in and deleting them rather than maintaining long-lived branches.
- Prefers short, direct command-style communication (e.g. "continue", "commit and fix", "review").

## Working Style

- Works from structured plans (PRD, PLAN documents) with explicit milestones and verification gates.
- Holds implementation output accountable to documented specifications — code-path existence is not sufficient; user-facing gates must be demonstrably satisfied.
- Requests thorough, structured code review before shipping, with ranked findings and verification of each.
- When issues are found in review, expects the top correctness bugs to be fixed before shipping.

## Repeated Workflows

- Branch workflow: merge feature branch into main/master via fast-forward, push, delete the feature branch.
- Plan-driven implementation: reviews structured plan documents, then implements them in dependency order, testing as they go.
