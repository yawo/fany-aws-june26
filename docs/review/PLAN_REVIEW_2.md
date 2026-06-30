# Fany — PLAN.md implementation review (round 2)

> Second pass over the implementation against `PLAN.md`, the
> `AGENTS_00.md`–`AGENTS_11.md` work packages, `EXEC.md` waves, and the §6
> cross-cutting success criteria. The first pass (`docs/review/PLAN_REVIEW.md`)
> raised six gaps; this pass re-verifies each of them against the current
> worktree, then scans for gaps the first pass did not surface. Each finding
> carries `file:line` evidence + the concrete fix.

## Verification baseline (re-run, all green at review time)

Commands run from the repo root on the unmodified worktree:

- `make lint` (`uv run ruff check packages services tests`) — All checks passed
  (one deprecation warning: `tool.uv.dev-dependencies` is deprecated; see
  non-blocking observation 1).
- `make typecheck` — `mypy --strict` clean on `packages` (19 files) **and** on
  all eight services, including `services/rules/src/fany_rules` (12 files)
  which was the subject of GAP 1. Total: 9 mypy invocations, all "Success:
  no issues found".
- `uv run pytest tests -m "not integration and not load"` — **345 passed,
  2 skipped**.
- `uv run pytest tests/e2e -v` (hermetic M9 gate) — **38 passed, 2 skipped**.
  The two skips are the `REQUIRES_INFRA=1` live-container variant
  (`tests/e2e/test_wirecard.py::test_wirecard_pipeline_live_containers`) and
  the `REQUIRES_AGENTS_08=1` live Presidio variant
  (`tests/e2e/test_presidio_integration.py::test_live_presidio_pipeline`).
- `uv run pytest tests` (everything collectable) — **383 passed, 24 skipped**.
- `cd portal && npm run test` (Vitest) — 5 files, **18 passed**.
- `cd portal && npm run build` (`tsc -b && vite build`) — green, 42 modules
  transformed.
- `docker compose -f infra/docker-compose.yml config --quiet` — exit 0.

The M9 gate (`make e2e` / `tests/e2e/test_wirecard.py`) passes hermetically and
now surfaces **all four** PRD red flags (see GAP-6 resolution below). The
single source of truth for "done" (PLAN §7) is green.

---

## Status of the six gaps from `docs/review/PLAN_REVIEW.md`

All six are resolved at the evidence level. Each is closed with file:line
proof; the round-1 fix was applied correctly and nothing regressed.

### GAP 1 — Rules service missing from `make typecheck` + failing `mypy --strict` — RESOLVED

**Round-1 evidence (was):** `Makefile` typecheck target omitted
`services/rules`; `mypy --strict` on `services/rules` reported 13 errors;
`pyproject.toml:85-86` declared `fany_rules.*` strict but it was "never wired
in".

**Round-2 verification (now):**
- `Makefile:48` — `uv run mypy --strict --config-file=pyproject.toml services/rules/src/fany_rules`
  is present in the `typecheck:` target. Every service (ingestion, graph,
  agents, models, audit, output, portal, rules) is listed
  (`Makefile:41`–`Makefile:48`).
- `make typecheck` runs clean: `Success: no issues found in 12 source files`
  for `services/rules/src/fany_rules`.
- The specific round-1 errors are fixed:
  - `op_constant` now returns `Any`
    (`services/rules/src/fany_rules/operators.py:81` —
    `def op_constant(spec: dict[str, Any], ctx: Context) -> Any:`), so the
    "Returning Any from function declared to return bool" error is gone.
  - No unused `# type: ignore` comments remain in the rules service: the only
    surviving `type: ignore` is a deliberate `# type: ignore[no-any-return]`
    at `services/rules/src/fany_rules/api/app.py:123` (runner attribute
    typed as `Any` by FastAPI's `app.state`).
  - `types-PyYAML>=6,<7` is in dev dependencies
    (`pyproject.toml:60`), so `import yaml` in
    `services/rules/src/fany_rules/pack.py:15` is typed.
  - The `PostgresRuleStore` Protocol question is moot: `build_store`
    (`services/rules/src/fany_rules/store.py:540`) is annotated
    `-> RuleStore` and returns either `InMemoryRuleStore` (declared as a
    `RuleStore` Protocol implementer) or `PostgresRuleStore`, both of which
    satisfy the structural Protocol. mypy accepts it.

**Status:** closed. No follow-up.

### GAP 2 — `infra/init/rules_schema.sql` referenced but missing; `PostgresRuleStore` a stub — RESOLVED

**Round-1 evidence (was):** `infra/init/` had only `00-extensions.sql`,
`audit_schema.sql`, `falkor_schema.cypher`; `PostgresRuleStore` had only
`__init__`, `_connect`, `close` — no store methods; no integration test.

**Round-2 verification (now):**
- `infra/init/rules_schema.sql` exists (45 lines) and is mounted by the
  postgres container: `infra/docker-compose.yml:20` —
  `- ./init:/docker-entrypoint-initdb.d:ro`. It defines append-only
  `rules`, `rule_releases`, `rule_feedback` tables with
  `PRIMARY KEY (rule_id, rule_version)` on `rules`, `version` PK on
  `rule_releases`, and `ulid` PK on `rule_feedback` — exactly the append-only
  shape round 1 specified, mirroring `audit_schema.sql` style.
- `PostgresRuleStore` (`services/rules/src/fany_rules/store.py:227`) now
  implements the full `RuleStore` surface: `upsert_rule` (l. 252), `get_rule`
  (l. 264), `list_rules` (l. 276), `latest_version` (l. 289),
  `create_release` (l. 302), `get_release` (l. 341), `list_releases` (l. 354),
  `activate_release` (l. 364), `current_release` (l. 406), `record_feedback`
  (l. 420), `list_feedback` (l. 484), `close` (l. 516). Every method is marked
  `# pragma: no cover - integration only`, matching the audit-service pattern.
- Integration test exists: `tests/rules/test_postgres_store.py` (gated by
  `REQUIRES_INFRA=1`, `pytestmark = pytest.mark.integration` at l. 25) with
  tests for schema presence, upsert/get round-trip, list-by-status,
  latest-version semver, release lifecycle, feedback, etc.

**Status:** closed. No follow-up. (Round-2 note: this test is in the 24
skipped set without `REQUIRES_INFRA=1`; the §6 "services have an integration
test against real containers" bar is met for rules. Whether *every* service
meets that bar is a new finding — see NEW-GAP-2.)

### GAP 3 — `infra/.env.example` missing 6 vars — RESOLVED

**Round-1 evidence (was):** `PRESIDIO_ENABLED`, `PRESIDIO_ENDPOINT`,
`TRAINING_EXPORT_ENABLED`, `FANY_RULES_DATA_ROOT`, `FANY_REDIS_URL`,
`FANY_MATERIALITY_THRESHOLD` were all absent; a dangling comment at line 62.

**Round-2 verification (now):** all six are present with sensible defaults:
- `infra/.env.example:62` — `PRESIDIO_ENABLED=false`
- `infra/.env.example:63` — `PRESIDIO_ENDPOINT=http://presidio:5000`
- `infra/.env.example:148` — `TRAINING_EXPORT_ENABLED=false`
- `infra/.env.example:150` — `FANY_RULES_DATA_ROOT=`
- `infra/.env.example:155` — `FANY_MATERIALITY_THRESHOLD=0.05`
- `infra/.env.example:163` — `FANY_REDIS_URL=redis://localhost:6379/0`

The Presidio entries sit under the `# ---- Encryption / anonymisation`
section immediately after its comment block (no dangling comment). The
`FANY_*` overrides sit under their owning sections. Defaults match the code
defaults (`services/output/src/fany_output/pack_service.py:62` defaults
`FANY_MATERIALITY_THRESHOLD` to `"0.05"`, etc.).

**Status:** closed. No follow-up.

### GAP 4 — `docs/architecture.md` missing 5 of 12 agent slices — RESOLVED

**Round-1 evidence (was):** only 7 of 12 slices present
(AGENTS_00/02/03/05/06/07/10); missing AGENTS_01/04/08/09/11.

**Round-2 verification (now):** `grep "^## AGENTS_" docs/architecture.md`
returns all eight agent-owned slices plus the foundation slice:
- `## AGENTS_01 slice — Ingestion & Document Management (Layer 1)`
- `## AGENTS_04 slice — Rules Engine (Layer 4)`
- `## AGENTS_05 slice — Agent Harness & Router`
- `## AGENTS_06 slice — Specialist Accounting Agents (Layer 3)`
- `## AGENTS_07 slice — Financial Models (Layer 5)`
- `## AGENTS_08 slice — Audit Trail & Feedback Pipeline (Layers 2/3)`
- `## AGENTS_09 slice — Output Layer (Layer 1 + Layer 2)`
- `## AGENTS_11 slice — Wirecard Demo & End-to-End Compliance`

(AGENTS_00 is the foundation section, AGENTS_02/03/10 were already present in
round 1.) All 12 work packages now have a dedicated architecture slice, as
PLAN §6 requires.

**Status:** closed. No follow-up.

### GAP 5 — `deer-flow` harness is a from-scratch shim, not vendored bytedance/deer-flow — RESOLVED (accepted deviation)

**Round-1 evidence (was):** `deer-flow` compose container was
`python:3.12-slim` + `sleep infinity`; `deerflow.py` was a ~45-line shim
vendoring the *contract* not the code; no `bytedance/deer-flow` package
vendored; round 1 recommended either vendoring the real package or recording
an ADR.

**Round-2 verification (now):** the lightest option (ADR) was taken, and it is
done properly:
- `docs/adr/0001-deer-flow-in-process-shim.md` exists and is complete:
  Status "Accepted (deviation from PRD/PLAN letter, signed off in
  `docs/review/PLAN_REVIEW.md` GAP 5)", dated 2026-06-27, owner AGENTS_05. It
  records the context (PRD/AGENTS_00 mandate), the decision (vendor the
  contract, not the package), the rationale (four concrete reasons: different
  state model, different graph dialect, streamlit UI dependency, the contract
  is what matters), and the consequences (positive/negative/neutral).
- `services/agents/src/fany_agents/harness/deerflow.py` docstring (l. 1–30)
  states the deviation explicitly and points at the ADR
  ("deviation recorded in `docs/adr/0001-deer-flow-in-process-shim.md`").
- The `deer-flow` compose container
  (`infra/docker-compose.yml:108`–`infra/docker-compose.yml:116`) is still
  `python:3.12-slim` + `command: ["sleep", "infinity"]`, but the comment now
  explains it is a placeholder kept so a future migration to the real package
  has its runtime image available without a compose rewrite. This is the
  ADR's recorded "Neutral" consequence.

**Status:** closed as an accepted, documented deviation. This is the right
call: vendoring the bytedance package (a streamlit/CLI research demo) would
violate the spirit of the PRD ("do not write a competing orchestrator" — two
graph dialects is worse than one) while preserving none of the benefit. The
ADR is the letter-compliant record.

**Round-2 note:** this is *not* a green light to leave it forever. The ADR's
"Negative" consequence is honest: the letter of "vendor its python
entrypoint" is unmet. If a future milestone wants to close the letter, the
path is (a) extract deer-flow's loop into a vendored `deer_flow` python
package behind the existing `DeerFlowHarness` interface, or (b) update
AGENTS_00 to drop the mandate and rely on the ADR. Neither is needed for the
M9 gate.

### GAP 6 — Hermetic E2E surfaced only 3 of 4 PRD red flags; the 4th was skip — RESOLVED

**Round-1 evidence (was):** `test_each_prd_red_flag_category_is_self_describing
[revenue_cashflow_divergence]` was SKIPPED; the Wirecard 2017 fixture's
growth-vs-cashflow gap did not exceed `_GROWTH_DIVERGENCE_PP = 15.0` pp.

**Round-2 verification (now):** all four red flags surface, with no skips:
- `tests/e2e/test_red_flags.py` — 10 tests, **all pass, none skipped**. The
  per-category parametrised test
  (`test_each_prd_red_flag_category_is_self_describing`, parametrised over
  `sorted(EXPECTED_RED_FLAG_CATEGORIES)` = all four categories) now asserts
  each flag carries confidence in [0,1], a non-empty
  `recommended_verification`, and a non-empty `target_ulid`. The skip is gone;
  the test docstring says the fixture "carries a sharp revenue-vs-cashflow
  divergence (revenue grew ~66% while operating cash flow fell), so all four
  categories must surface".
- `tests/e2e/golden/adjusted_financials.json` carries all four PRD flag
  categories plus `goodwill_impairment_risk`:
  `['auditor_language_deviation', 'goodwill_impairment_risk',
  'off_balance_sheet', 'related_party_concentration',
  'revenue_cashflow_divergence']` — all four expected categories present.
- `data/datasets/wirecard/manifest.json:43-47` lists all four expected red
  flags, and the 2017 fixture description now says it "Carries the four PRD
  red flags" (`manifest.json:34`).
- The related-party + prior-period enrichment that the flag logic consumes is
  still done in `tests/e2e/_enrichment.py` (see NEW-GAP-1 — that test-side
  enrichment is now the documented upstream gap, not a skipped test).

**Status:** closed. No follow-up on the flag surfacing itself. The
underlying AGENTS_03 enrichment gap is tracked separately (NEW-GAP-1).

---

## New gaps the first pass did not surface

These are fidelity items against PLAN §1/§2.2/§6 and the PRD ***IMPORTANT***
block that the first pass did not flag. None of them break the M9 gate;
they are about PLAN-letter fidelity and production-readiness outside the
hermetic run.

### NEW-GAP-1 — AGENTS_03 disclosure/prior-period enrichment is a test-side helper, not in the linker

**Evidence**
- `tests/e2e/_enrichment.py:1-37` (docstring): "AGENTS_03's cross-document
  linker writes QUALIFIES / CONTRADICTS / EXPLAINS edges between line items
  and footnotes/disclosures, but it does not yet *enrich* a line item with the
  disclosure-derived amount (e.g. parse 'Revenue comprises EUR 400m from
  related parties' and attach `extra.related_party_amount`) or attach the
  prior-period value (`extra.prior_value`) from the previous year's filing."
- The helper performs: (1) attaching `extra.prior_value` from the prior-year
  filing so the revenue specialist's growth-vs-cashflow divergence check
  fires; (2) parsing the related-party footnote and attaching
  `extra.related_party_amount` so the related-party rule + specialist fire;
  (3) marking one-off operating expenses so the one-off add-back rule fires.
- The rules engine (`cfi.revenue.related_party_concentration`) and the
  revenue specialist (`_related_party_share` / `_growth_rate`) consume these
  `extra` fields, so **without the test-side helper, two of the four PRD red
  flags would not surface in a production run** even though the underlying
  evidence (footnote + prior period) is in the graph.
- This is honestly documented: `docs/compliance/eu_ai_act.md` §Known gaps
  lists it as a follow-up for AGENTS_03, and `_enrichment.py` says the gap is
  "tracked as a follow-up for AGENTS_03 so a production run does not depend
  on the test-side helper."

**PLAN/criteria violated**
- PLAN §3 dependency graph: AGENTS_03 (L2 extraction & cross-document
  linker) is a dependency of AGENTS_04 (rules) and AGENTS_06 (specialists).
  The linker is meant to *produce* the enriched line items the downstream
  rules/specialists consume, not just the edges.
- AGENTS_11 M9 gate ("Full Wirecard 2016-2018 run end-to-end surfaces ≥3 of
  the 4 PRD red flags") passes *because* of the test-side helper. The
  gate is green, but a production run against real filings would not surface
  `related_party_concentration` or `revenue_cashflow_divergence` without
  manual enrichment.

**Fix**
Implement the enrichment inside the linker itself
(`services/graph/src/fany_graph/linker/`), gated behind the existing
LangGraph `write` node, so production runs attach `extra.prior_value` and
`extra.related_party_amount` from the QUALIFIES edges the linker already
writes. Then delete `tests/e2e/_enrichment.py` (or reduce it to a no-op
assertion that the linker already enriched). This is a real AGENTS_03
follow-up, not a doc-only change.

**Severity:** medium. The M9 gate is honest about it (the helper is visible
and documented), but the gap between "demo green" and "production green" is
exactly this enrichment.

### NEW-GAP-2 — Several services have no service-level integration test against real containers

**Evidence**
PLAN §6: "services have an integration test against real containers
(testcontainers or compose)." `testcontainers` is not used anywhere in the
repo (no `testcontainers` import or dependency in `pyproject.toml`). The bar
is therefore "an integration test gated by `REQUIRES_INFRA=1` against the
compose containers."

Per-service audit (grep for `REQUIRES_INFRA` / `pytest.mark.integration` in
each `tests/<svc>/`):
- `tests/ingestion/` — has `test_integration_redis.py` (REQUIRES_INFRA).
- `tests/rules/` — has `test_postgres_store.py` (REQUIRES_INFRA, GAP 2 fix).
- `tests/extraction/` — has `test_redis_checkpoint.py` (REQUIRES_INFRA).
- `tests/graph/` — **no** infra-gated test. `tests/graph/conftest.py:3`
  explicitly says "Hermetic: in-memory store + the repo's IFRS data files.
  No live FalkorDB." `FalkorDBGraphStore`
  (`services/graph/src/fany_graph/store/base.py:164`) is fully implemented
  (write_node, get_node, query, neighbours, etc.) but has zero live-container
  test coverage.
- `tests/agents/` — `test_chaos_resumability.py` is marked `integration` but
  is hermetic (in-process chaos). No `REQUIRES_INFRA` test against the live
  agents container or the Redis checkpointer in production mode.
- `tests/models/` — **no** infra-gated test. The Damodaran refresh cron
  (`services/models/src/fany_models/damodaran_refresh.py`) is unit-tested
  hermetically but never exercised against the `arq-scheduler` container
  except via `tests/infra/test_arq_scheduler.py` (which only checks container
  health + queue acceptance, not the refresh job itself).
- `tests/audit/` — **no** infra-gated test. `PostgresAuditStore`
  (`services/audit/src/fany_audit/store/base.py:284`) is fully implemented
  but has no `REQUIRES_INFRA` test mirroring `tests/rules/test_postgres_store.py`.
  `tests/infra/test_compose_health.py` only checks ports + smoke `/healthz`,
  not the audit store round-trip against postgres.
- `tests/output/` — **no** infra-gated test.
- `tests/portal/` — has `test_lighthouse.py` etc. but these are unit/BFF
  tests, not container integration.

**PLAN/criteria violated**
- PLAN §6: "services have an integration test against real containers
  (testcontainers or compose)." Four services (graph, models, audit, output)
  have no such test; agents has only a hermetic chaos test.

**Fix**
Add a `REQUIRES_INFRA=1` integration test per missing service, mirroring the
`tests/rules/test_postgres_store.py` pattern:
- `tests/graph/test_falkordb_store.py` — round-trip write_node/get_node/query
  against the live `falkordb` container.
- `tests/audit/test_postgres_store.py` — round-trip append/list/get/trace
  against live postgres + `audit_schema.sql`.
- `tests/models/test_damodaran_refresh_live.py` — trigger the arq refresh job
  against the live `arq-scheduler` container and assert a versioned
  snapshot is written.
- `tests/output/test_pack_service_live.py` — `POST /output/pack` against the
  live output container with a seeded deal.

**Severity:** low-to-medium. The M9 E2E gate exercises the whole pipeline
hermetically, and the live-container variant
(`tests/e2e/test_wirecard.py::test_wirecard_pipeline_live_containers`)
proves the container wiring is sound. But §6's per-service integration-test
bar is not literally met for graph/models/audit/output.

### NEW-GAP-3 — Presidio real-HTTP path is `NotImplementedError`, not a real client

**Evidence**
- `services/ingestion/src/fany_ingestion/presidio.py:46-49`: when
  `presidio_enabled=True`, the code does **not** POST to
  `{presidio_endpoint}/anonymise`; it raises
  `NotImplementedError("Real Presidio HTTP client is owned by AGENTS_08;
  enable once deployed.")`.
- `docs/audit/presidio_config.md:76-77` documents the flag as if the real
  HTTP call exists ("When `true`, the service POSTs to
  `{PRESIDIO_ENDPOINT}/anonymise`"), which is not yet true.
- `tests/e2e/test_presidio_integration.py::test_live_presidio_pipeline`
  (gated by `REQUIRES_AGENTS_08=1`) exists but is skipped without infra; it
  would hit the `NotImplementedError` if the flag were flipped today.
- The PRD ***IMPORTANT*** block lists "Presidio anonymisation" as a
  cross-cutting mandate; PLAN §9 EU AI Act map assigns "Data governance"
  to AGENTS_08 with artifact "Presidio anonymisation in ingestion + before
  external LLM calls."

**PLAN/criteria violated**
- PRD ***IMPORTANT***: "Presidio anonymisation."
- PLAN §9: AGENTS_08 owns "Presidio anonymisation in ingestion + before
  external LLM calls" — the ingestion half is a `NotImplementedError` stub.
- The mock fixture path is fine for dev/CI, but flipping `PRESIDIO_ENABLED`
  in production crashes instead of anonymising.

**Fix**
Implement the real HTTP client in
`services/ingestion/src/fany_ingestion/presidio.py` (POST to
`{presidio_endpoint}/anonymise` with the text + entity list, parse the
anonymised text + findings, set `skipped=False`). Wire it behind the existing
`presidio_enabled` flag so dev stays hermetic. Then un-skip
`test_live_presidio_pipeline` and run it against a real Presidio container
(AGENTS_00 owns the image per `presidio_config.md:77`).

**Severity:** medium for production; low for the M9 gate (the mock fixture
satisfies the hermetic trail). This is the largest "demo green, prod red"
item after NEW-GAP-1.

### NEW-GAP-4 — Cohere embedder instantiates `openai.OpenAI` directly, bypassing `packages/fany-llm`

**Evidence**
- `services/graph/src/fany_graph/linker/embeddings.py:171` —
  `from openai import OpenAI`; l. 175 —
  `self._client = OpenAI(base_url=base_url, api_key=api_key)`. This is the
  only direct `openai.OpenAI(...)` instantiation outside `packages/fany-llm`
  in the whole codebase.
- It reads `COHERE_BASE_URL` / `COHERE_API_KEY` env directly
  (`embeddings.py:172-173`), not the `LLM_<CATEGORY>_OPENAI_*` env that
  `packages/fany-llm` router uses.
- `packages/fany-llm/src/fany_llm/router.py:22` (`get_client(category)`)
  raises `ValueError` for unknown categories; `LLM_CATEGORIES`
  (`packages/fany-config/src/fany_config/settings.py:15`) is
  `("fast_extract", "judgment", "critical_flag")` — there is no `embeddings`
  category, so the embedder cannot route through `fany-llm` as-is.

**PLAN/criteria violated**
- PLAN §6: "Every LLM call goes through `packages/fany-llm` — no direct
  OpenAI-client instantiation in services." This is a direct, literal
  violation: `services/graph` instantiates `openai.OpenAI` directly.
- The intent of the rule (single place for LLM config, key rotation, cost
  tracking) is partly defeated: Cohere embedding calls bypass the
  `fany-llm` router and the `fany-obs` LLM cost tracker
  (`packages/fany-obs/src/fany_obs/llm_tracker.py`).

**Fix (judgment call)**
Two options:
1. **Extend the router** — add an `embeddings` (or `cohere_embed`) category
   to `LLM_CATEGORIES` + the settings pydantic model + `.env.example`, and
   have `CohereEmbedder._ensure_client` call `get_client("embeddings")`
   instead of instantiating `OpenAI` directly. This matches the §6 letter
   and gives embeddings the same cost-tracking/rotation as chat. The cost is
   a new env surface (`LLM_EMBEDDINGS_OPENAI_*`) and a slight widening of the
   `LLM_CATEGORIES` contract.
2. **Document an exception** — record in `docs/architecture.md` (AGENTS_02
   slice) and an ADR that embeddings are deliberately outside the
   `fany-llm` chat router because they use a different API surface
   (`embeddings.create`, not `chat.completions.create`) and a different
   provider (Cohere, not the chat LLM). Add a `# type: ignore`-free comment
   pointing at the ADR.

Recommend option 1 — it is small, it closes the §6 letter, and it gives the
Cohere path the same observability as every other LLM call. Option 2 is
acceptable only if the team explicitly decides embeddings are out of the
router's scope.

**Severity:** low. The Cohere path is off by default (`USE_COHERE_EMBED`
defaults to falsy; the default embedder is `BGE3Embedder` with a local hash
fallback). But §6 is a "every LLM call" rule, and this is one.

---

## Non-blocking observations (carry over from round 1, still present)

These are warnings/cosmetic items, not failures. Mentioned so they get cleaned
up eventually; do not block the gate.

1. **`tool.uv.dev-dependencies` deprecation** — `pyproject.toml:48-49` still
   uses `[tool.uv] dev-dependencies = [...]`. uv prints
   "warning: The `tool.uv.dev-dependencies` field ... is deprecated; use
   `dependency-groups.dev` instead" on every `uv run`. Migrate to
   `[dependency-groups] dev = [...]`.
2. **`pytest-asyncio` fixture-loop-scope warning** —
   `pyproject.toml` `[tool.pytest.ini_options]` has no
   `asyncio_default_fixture_loop_scope`. pytest-asyncio prints
   "The configuration option `asyncio_default_fixture_loop_scope` is unset"
   on every run. Add `asyncio_default_fixture_loop_scope = "function"`.
3. **FastAPI testclient `httpx2` deprecation** — Starlette prints
   "Using `httpx` with `starlette.testclient` is deprecated; install
   `httpx2` instead." Cosmetic; the pinned `httpx==0.27.2`
   (`pyproject.toml:55`) works.
4. **`Simulator.test.tsx:60` fragile mock binding** —
   `(getAccessToken as () => string | null) = vi.fn(...) as unknown as typeof getAccessToken;`
   reassigns an imported binding, which vite/esbuild logs a warning about at
   transform time (tests still pass). Rewrite to
   `vi.mock("../lib/bff", ...)` covering `getAccessToken` instead of
   reassigning the binding.
5. **Golden snapshot still shows `1 critical flag(s)` / `Do not proceed` /
   `Low` QoE** (`tests/e2e/golden/one_page.txt`) — this is consistent with
   the now-four-flag outcome (the top-3 table surfaces `goodwill_impairment_risk`
   as the critical one). No drift; revisit only if the red-flag mix changes.

---

## Compliance map re-check (PLAN §9)

Every EU AI Act requirement still maps to an owning agent with a live
artifact:

| Requirement | Owner | Artifact (verified) |
| :-- | :-- | :-- |
| Transparency & traceability (Art. 13) | AGENTS_08 | `services/audit/src/fany_audit/export/service.py` signed export + `GET /audit/trace/{ulid}`; `tests/e2e/test_audit_completeness.py` |
| Risk management & quality assurance | AGENTS_04 | `services/rules/src/fany_rules/evaluator.py` deterministic eval; `infra/init/rules_schema.sql` versioned rows |
| Human oversight (Art. 14) | AGENTS_08 → AGENTS_04 | `services/rules/src/fany_rules/runner.py` `feedback.received` publisher; `services/audit/src/fany_audit/feedback/pipeline.py` |
| Record-keeping (Art. 12) | AGENTS_08 | `infra/init/audit_schema.sql` append-only; `tests/audit/test_append_only.py` |
| Accuracy & robustness | AGENTS_06 | `services/agents/src/fany_agents/specialists/` confidence on every flag; `tests/e2e/test_red_flags.py` asserts confidence ∈ [0,1] |
| Data governance | AGENTS_08 | `docs/audit/presidio_config.md` + mock fixture — **real HTTP path is NEW-GAP-3** |
| Accountability | AGENTS_11 | `docs/compliance/eu_ai_act.md` evidence pack assembled; `tests/e2e/test_compliance_pack.py` |

The one §9 item with a fidelity gap is Data governance (Presidio real client
is `NotImplementedError`) — tracked as NEW-GAP-3.

---

## How to re-run this review

```bash
# Lint + typecheck (all 9 mypy invocations incl. rules)
make lint
make typecheck

# Full unit + hermetic E2E (M9 gate, no infra needed)
uv run pytest tests -m "not integration and not load"
uv run pytest tests/e2e -v

# Infra + live variants (needs docker)
docker compose -f infra/docker-compose.yml up -d
REQUIRES_INFRA=1 uv run pytest tests/infra tests/e2e tests/rules tests/ingestion tests/extraction

# Portal
cd portal && npm run test && npm run build

# Compose validity
docker compose -f infra/docker-compose.yml config --quiet
```

The single source of truth for "done" remains `make e2e` (PLAN §7); it is
green hermetically and now surfaces all four PRD red flags. The new gaps
(NEW-GAP-1 through NEW-GAP-4) are about production-readiness and §6 letter
fidelity outside the hermetic run, not about the gate failing.

## Round-2 remediation (applied)

All four new gaps + the actionable non-blocking observations from this
review have been addressed in the worktree. Verification (hermetic):

- `make lint` green; `make typecheck` green on all 9 mypy invocations
  (now 26 graph source files incl. the new `linker/enrichment.py`).
- `uv run pytest tests -m "not integration and not load"` — 359 passed,
  2 skipped (was 345/2; the +14 are the new enrichment, Presidio HTTP,
  fany_llm embeddings, and updated settings tests).
- `uv run pytest tests/e2e -v` — 38 passed, 2 skipped (unchanged; the
  golden snapshot stays byte-identical because the enrichment runs after
  `write_edges`).
- `cd portal && npm run test && npm run build` — 18 passed; build green.
- `docker compose -f infra/docker-compose.yml config --quiet` — exit 0.

Per-finding remediation:

- **NEW-GAP-1 (linker enrichment is test-side).** Closed. The enrichment
  now lives in the AGENTS_03 linker itself
  (`services/graph/src/fany_graph/linker/enrichment.py`), wired as the
  `enrich_line_items` node after `write_edges`. It attaches
  `extra.prior_value` (prior annual report), `extra.related_party_amount`
  (parsed from a related-party footnote via the QUALIFIES edge), and
  `extra.one_off` (from a one-off / restructuring disclosure), idempotently
  (the new `GraphStore.update_node_extra` / `GraphRegistry.update_node_extra`
  merge additively and never overwrite an existing key). The test-side
  `tests/e2e/_enrichment.py` is reduced to a no-op regression guard that
  asserts the linker already enriched the slice. Covered by
  `tests/extraction/test_enrichment.py` (7 tests).
- **NEW-GAP-2 (per-service infra integration tests).** Closed. Added
  REQUIRES_INFRA-gated integration tests mirroring
  `tests/rules/test_postgres_store.py`:
  `tests/graph/test_falkordb_store.py` (node/edge/enrichment round-trip
  against the live `fany-falkordb`), `tests/audit/test_postgres_store.py`
  (append-only CRUD + duplicate-ULID rejection against live postgres +
  `audit_schema.sql`), `tests/models/test_damodaran_refresh_live.py`
  (`POST /models/damodaran/refresh` against the live models container),
  `tests/output/test_pack_service_live.py` (`POST /output/pack` against
  the live output container + PDF download round-trip).
- **NEW-GAP-3 (Presidio real-HTTP is `NotImplementedError`).** Closed.
  `services/ingestion/src/fany_ingestion/presidio.py` now POSTs to
  `{PRESIDIO_ENDPOINT}/anonymise` against the AGENTS_08
  `AnonymiseResponse` contract when `PRESIDIO_ENABLED=true`, failing
  closed (RuntimeError, never silent passthrough) on transport/parse
  errors. Covered by `tests/ingestion/test_presidio_http.py` (4 tests,
  incl. an in-process Presidio stub + fail-closed posture).
- **NEW-GAP-4 (Cohere embedder bypasses `fany-llm`).** Closed. The Cohere
  embedder now routes through a new `fany_llm.create_embeddings` helper
  (optional `embeddings` LLM category in `fany_config.Settings`) so the
  call is logged against the same cost tracker + base URL/key config as
  every chat call. The only direct `openai.OpenAI` instantiation outside
  `packages/fany-llm` is gone. Covered by `tests/fany_llm/test_embeddings.py`
  (3 tests).
- **Obs 1 (uv dev-dependencies deprecation).** Closed. Migrated to
  `[dependency-groups] dev = [...]`; the `tool.uv.dev-dependencies`
  deprecation warning is gone.
- **Obs 2 (pytest-asyncio loop scope).** Closed. Added
  `asyncio_default_fixture_loop_scope = "function"` to
  `[tool.pytest.ini_options]`; the `asyncio_default_fixture_loop_scope
  unset` warning is gone.
- **Obs 4 (Simulator.test.tsx fragile mock binding).** Closed. Rewrote the
  reassign-an-imported-binding pattern to a `vi.mock("../lib/bff", ...)`
  covering `getAccessToken`; the vite/esbuild transform-time warning is
  gone (portal tests + build green).
- **Obs 3 (FastAPI testclient httpx2 deprecation)** and **Obs 5 (golden
  snapshot top-3 table)** left as-is: cosmetic / no-drift items the review
  itself flagged as revisit-only-on-change.

## Summary

- **Round-1 gaps 1–6:** all resolved, verified with file:line evidence.
- **New gaps:** NEW-GAP-1 (linker enrichment is test-side), NEW-GAP-2
  (four services lack per-service infra integration tests), NEW-GAP-3
  (Presidio real HTTP is `NotImplementedError`), NEW-GAP-4 (Cohere embedder
  bypasses `fany-llm`). None break the M9 gate; NEW-GAP-1 and NEW-GAP-3 are
  the most material for production fidelity.
- **Gate status:** `make e2e` green hermetically; all four PRD red flags
  surface; golden snapshot consistent; portal builds; compose valid.
