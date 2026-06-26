# AGENTS_02 — Graph Schema & IFRS Normalisation (Layer 2)

> Depends on: `AGENTS_00`.
> PRD decision: Build & own (Category 1). Core IP: financial entity schema in FalkorDB + IFRS normalisation mapping.

## Goal

Define the proprietary financial-entity graph schema in FalkorDB and build the IFRS
normalisation mapping service that converts reported line items into canonical IFRS names
across European accounting conventions. This schema is a stated moat (PRD Session 3) and must
evolve safely with versioning.

## Scope

**In**
- FalkorDB node/edge schema (`services/graph/schema/`):
  - Nodes: `Company`, `ReportingPeriod`, `Statement` (bs|pl|cf|notes|md&a|external_signal), `LineItem`, `Footnote`, `Disclosure`, `ManagementStatement`, `Adjustment`, `Flag`, `SourceDocument`.
  - Edges: `REPORTS`, `CONTAINS`, `QUALIFIES`, `CONTRADICTS`, `EXPLAINS`, `ADJUSTED_TO`, `SOURCED_FROM`, `REFERS_TO`.
- Cypher init script `infra/init/falkor_schema.cypher` (idempotent).
- IFRS normalisation service `services/graph/ifrs/`:
  - Canonical IFRS line-item taxonomy (seed from IAS 1 + IFRS 15/16, extensible).
  - `POST /ifrs/normalise` → `{reported_label, jurisdiction, statement} -> {canonical_ifrs, confidence, rule_id}`.
  - Fuzzy + LLM hybrid matcher via `fany_llm` (`fast_extract`); deterministic map first, LLM fallback.
  - Versioned mapping: `ifrs_mapping_version`, append-only CSV/JSON under `data/ifrs/`.
- Graph write API `POST /graph/entities` (used by AGENTS_03) — strict schema validation.
- **Graph read API** `GET /graph/query` (used by AGENTS_10 BFF) — returns nodes + edges for knowledge-graph explorer, server-side query, no DB creds exposed.
- Schema migration/versioning: every node carries `schema_version`; migrations are additive.

**Out**
- Actual extraction from documents (AGENTS_03).
- Adjustment/flag semantics (AGENTS_04, AGENTS_06) — only the node types.

## Dependencies

- `AGENTS_00` (FalkorDB, config, LLM, obs).
- Contract handshake with AGENTS_03: this agent owns the write API + schema; AGENTS_03 calls it.

## Contracts you publish

- `graph.write` API spec (OpenAPI) consumed by AGENTS_03.
- `graph.read` API spec (OpenAPI) consumed by AGENTS_10 BFF for knowledge-graph explorer: `GET /graph/query?deal_id=...&node_type=...&depth=...` → paginated nodes + edges.
- `ifrs.normalise` response schema.
- `data/ifrs/canonical_taxonomy.json` — the canonical IFRS names list (source of truth).

## Implementation notes

- FalkorDB is Cypher-compatible; use `redis-py` + `falkordb` client or HTTP.
- Canonical taxonomy seeded from public IAS 1/IFRS line items; do not over-build — start with ~120 names, extend as Wirecard data demands (AGENTS_11).
- Mapping confidence <0.7 → store with `pending_review` flag for AGENTS_08 feedback loop.
- Keep schema additive only across versions; never drop node types.

## Success criteria

- FalkorDB schema created on `docker compose up`; `MATCH (n) RETURN count(n)` works.
- Writing a `Company → ReportingPeriod → Statement → LineItem` chain succeeds; reading it back returns the same structure.
- `ifrs/normalise` maps `"Chiffre d'affaires"` (FR) and `"Umsatzerlöse"` (DE) to `Revenue` canonical with confidence ≥0.8.
- Unknown reported label returns `canonical=null, confidence<0.7, status=pending_review`.
- Re-running the seed is idempotent.

## Tests

- `tests/graph/test_schema.py`: create minimal chain; assert node labels + edge types.
- `tests/graph/test_ifrs_map.py`: known mappings (FR/DE/EN) → correct canonical; unknown → pending_review.
- `tests/graph/test_write_api.py`: invalid payload → 422; valid → 201; duplicate write of same ULID → 409 or returns existing.
- `tests/graph/test_read_api.py`: `GET /graph/query?deal_id=X` returns nodes + edges for deal; pagination works; depth limit enforced; no DB credentials in response.
- `tests/graph/test_versioning.py`: a node written under schema v1 is still readable after a v2 additive migration.

## Definition of done

Schema live, IFRS service resolves ≥20 seeded cross-jurisdiction mappings, OpenAPI published under `docs/`, and AGENTS_03 can call `POST /graph/entities` successfully.
