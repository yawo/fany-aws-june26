---
name: comprehensive-prd-review
description: Full comprehensive review of a codebase against its PRD, covering code, infrastructure, tests, and compliance with severity-classified findings
source: auto-skill
extracted_at: '2026-06-30T04:29:01.733Z'
---

# Comprehensive PRD Review Methodology

When performing a full comprehensive review of a codebase against its PRD (Product Requirements Document), follow this systematic approach:

## 1. Parallel Exploration Phase

Launch multiple exploration agents simultaneously to cover:
- **Shared packages/libraries** - contracts, types, utilities
- **Infrastructure layer** - docker-compose, Dockerfiles, init scripts, schedulers
- **Core services by layer** - ingestion, processing, analysis, output
- **Platform services** - auth, billing, admin, settings, etc.
- **Tests and docs** - E2E tests, compliance artifacts, API specs

This breadth-first approach catches issues that sequential review misses.

## 2. Infrastructure-Deep Analysis

Don't just review code. Infrastructure bugs are often deployment blockers:

- **Docker Compose**: Check every service has correct `networks` declaration. Services without `networks` in a named-network compose file get placed on the default network, becoming unreachable.
- **Init scripts**: Verify table creation order respects foreign key dependencies. Alphabetical execution means `admin_schema.sql` runs before `auth_schema.sql`.
- **Dockerfiles**: Check that workers/schedulers install required packages. Import-guarded code that always returns "skipped" is non-functional.
- **Healthchecks**: Verify ports match actual service bindings.

## 3. Systematic PRD Cross-Referencing

For each PRD layer/requirement:
1. State the requirement verbatim
2. Map to implementation evidence (file path, function, test)
3. Mark status: ✅ FULFILLED, ⚠️ PARTIAL, ❌ MISSING
4. Note any gaps with severity classification

## 4. Severity Classification

Classify all findings:

- **P1 - Production Blockers**: Prevents deployment or core functionality. Examples: network isolation, missing DB columns, FK constraint failures.
- **P2 - Functional Gaps**: Features incomplete or incorrect but not blocking. Examples: missing endpoints, in-memory-only caches, unimplemented year-2 features.
- **P3 - Polish/Non-blocking**: Documentation gaps, test coverage, code style. Examples: missing OpenAPI specs, placeholder load tests, monolithic modules.

## 5. Verification Commands

Run these to confirm current state (not assumptions):
```bash
# Lint
ruff check packages services tests

# Type check
mypy --strict packages/

# Tests
pytest tests/e2e/ -v
pytest tests/ --collect-only -q

# Metrics
find services/ -name "*.py" -path "*/src/*" | wc -l
find tests/ -name "*.py" | wc -l
```

## 6. Review Structure

Write the review with these sections:

1. **Verification Baseline** - commands run, metrics collected
2. **PRD Compliance Layer by Layer** - each layer with requirements table + gaps
3. **Infrastructure Review** - compose architecture, critical findings
4. **Shared Packages Review** - contracts, test coverage
5. **Compliance/Security** - regulatory requirements (EU AI Act, GDPR, etc.)
6. **Demo/E2E Gate** - flagship test coverage
7. **Test Coverage Summary** - by area, with quality observations
8. **Code Quality** - lint, type check, style observations
9. **Documentation Quality** - completeness, gaps
10. **Findings Summary** - all P1/P2/P3 items in tables
11. **Comparison with Previous Reviews** - what changed
12. **What Is Genuinely Excellent** - acknowledge strengths
13. **Recommended Fix Priority** - immediate/high/medium/low
14. **Conclusion** - verdict with actionable next steps

## 7. Key Patterns That Catch Bugs

- **Network declarations**: Every service in a named-network compose file MUST declare `networks`. Missing = isolation.
- **Init script ordering**: FK references must come after table creation. Alphabetical execution is unforgiving.
- **IF NOT EXISTS conflicts**: When two scripts create the same table with different columns, the second is a no-op. Check column overlap.
- **Worker package installation**: Cron workers that import-guard everything are non-functional if packages aren't installed.
- **In-memory vs persistent caches**: API endpoints returning cached data that disappears on restart = broken download links.

## Example Findings from Real Review

- **P1**: Service missing `networks: [fany.internal]` → unreachable from other containers
- **P1**: `users` table created by `admin_schema.sql` without `password_hash` column → auth fails
- **P1**: FK to `organizations` before table exists → schema init fails
- **P2**: arq worker installs no workspace packages → all cron tasks return "skipped"
- **P2**: Healthcheck probes wrong port → container marked unhealthy

This methodology catches deployment-blocking bugs that pure code review misses.