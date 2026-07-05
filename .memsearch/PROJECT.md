# Project Memory

## Current Direction
Implementing PLAN_ADDITION_2.md — six P0/P1 trust fixes (already shipped) plus seven new work packages (AGENTS_20–26): Evidence API, Flag lifecycle, Delta engine, Screening policy, Benchmarks, Share links, Deal Q&A. Working directly in `master` branch.

## Active Threads
- Code review on `HEAD~1` (commit e0ef65f) found 10 issues: 1 critical, 2 high-severity, 5 medium. Awaiting user direction on which to fix before shipping.
- Wirecard-fixture runtime verification gates (required by PLAN_ADDITION_2) are unreachable without all 17 services + Postgres/Redis/MinIO/FalkorDB running.

## Recent Progress
- AGENTS_20–26 backend cores implemented with 25 new tests; all 430 Python tests passing, 45 Portal vitest passing, `ruff` and `mypy --strict` clean.
- Portal React UI, PDF/PNG rasterization, and live engine wiring deliberately deferred.
- True incremental orchestration (AGENTS_23) implemented with `blast_radius()` heuristic and 5 passing tests.
- Fix applied for ingestion slowapi middleware (`limiter.test()` removed in 0.1.10).
- Golden file `tests/e2e/golden/one_page.txt` regenerated (two model numbers drifted).
- Committed 66 files (+5196 insertions) as `e0ef65f` on `master`; not yet pushed.

## Decisions
- Work directly in `master` branch (no permanent feature branches after merge).

## Risks and Constraints
- **Critical (P0):** `EvidencePanel` uses `<img src>` which cannot carry the Bearer token from sessionStorage — causes 401 errors on source-page images, breaking the flagship evidence gate for real users.
- **High (P1):** `incremental.filter_slice_to_specialists` ignores `CANONICAL_TO_SPECIALIST` name-based routing, silently dropping document types from incremental runs.
- **High (P1):** Cross-deal Q&A backstop defeated — non-matching questions fall through to `None` instead of denying.
- **Medium:** Benchmark chip inert in production (`OutputPackService` lacks `HttpBenchmarkLoader` wiring in `app.py:76`).
- **Pre-existing:** Flaky billing test (`test_http_sink_fans_into_notifications_inbox`) — passes 36/36 in isolation, fails under parallel load.
- Test harnesses inject dependencies that production lacks (image auth headers, `HttpBenchmarkLoader`), allowing wiring gaps to escape detection.

## Next Steps
1. Fix top correctness bugs from code review (EvidencePanel 401, incremental routing, Q&A backstop).
2. Push `master` commit.
3. Resolve Wirecard-fixture runtime verification gates (requires full sandbox environment).
4. Portal React UI for AGENTS_20–26 features.

## Cold Items
- Model configuration set to Fable 5 and saved as default (09:31 2026-07-04).
