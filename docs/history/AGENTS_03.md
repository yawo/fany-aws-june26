# AGENTS_03 — Extraction & Cross-Document Linker (Layer 2)

> Depends on: `AGENTS_00`, `AGENTS_01` (Docling JSON), `AGENTS_02` (graph write API + IFRS service).
> PRD decision: Build & own (Category 1). The cross-document linker is "a LangGraph orchestration problem."

## Goal

Extract financial entities (line items, footnote-qualified numbers, disclosures, management
statements, external signals) from Docling JSON emitted by AGENTS_01, normalise them via
AGENTS_02's IFRS service, write them to the FalkorDB graph, and run a LangGraph-based
cross-document linker that connects numbers in financial statements to footnotes,
management discussion, and external news that qualify/contradict/explain them.

## Scope

**In**
- `services/graph/extraction/`:
  - Statement parser: extracts balance sheet, P&L, cash-flow line items from Docling tables with page refs → `LineItem` nodes.
  - Footnote/disclosure extractor: maps footnotes to the line items they reference.
  - Management statement extractor: pulls MD&A sentences that reference financial figures.
  - External signal ingestor: ingests a news/press item as `external_signal` node.
- LangGraph linker (`services/graph/linker/`):
  - Nodes: `extract_candidates` → `embed` (BGE3 via pgvectorscale / Cohere embed-v3) → `retrieve_candidates` → `classify_relation` (qualifies/contradicts/explains) via `fany_llm.judgment` → `write_edges`.
  - State schema persisted per deal; resumable.
  - Writes `QUALIFIES|CONTRADICTS|EXPLAINS` edges via AGENTS_02's write API.
- Per-entity provenance: every node written carries `source_document_ulid`, `page`, `bbox`, `extractor_version`.
- `POST /extraction/run?deal_id=...` triggers the pipeline for all `ingested` docs of a deal.

**Out**
- Specialist accounting judgment (AGENTS_06).
- Rule firing (AGENTS_04) — linker only establishes relationships; rules consume them.
- Embedding model training (never build — PRD).

## Dependencies

- `AGENTS_01` for `DocumentRef` + Docling JSON + `document.ingested` events.
- `AGENTS_02` for graph write API + IFRS normalisation.
- `AGENTS_00` for `fany_llm`, pgvectorscale, BGE3/Cohere embedding config.

## Contracts you publish

- `POST /extraction/run` → `{deal_id, run_id, status}`; `GET /extraction/runs/{run_id}` → progress + counts.
- Linker edge metadata: `{relation, confidence, evidence:[{document_ulid, page, quote}]}`.

## Implementation notes

- Embeddings: BGE3 (local, no external call) for high-volume; Cohere embed-v3 via OpenAI-compatible API for cross-lingual when BGE3 confidence low. Configurable per call.
- LangGraph checkpointing to Redis (deer-flow harness state) — resumable on failure.
- Do not duplicate IFRS logic; call AGENTS_02.
- Quote extraction must preserve exact spans for the audit trail (AGENTS_08).

## Success criteria

- Running extraction on a fixture annual report produces ≥1 `LineItem` per major statement section, each with IFRS canonical name + page ref.
- On a fixture where a footnote qualifies a revenue number, the linker creates a `QUALIFIES` edge with confidence + a verbatim quote.
- On a fixture where a news article contradicts a reported figure, the linker creates a `CONTRADICTS` edge.
- A failed mid-run resumes from last checkpoint without re-writing existing nodes (idempotent on `(source_ulid, page, label)`).
- Every written node has non-null `source_document_ulid` and `page`.

## Tests

- `tests/extraction/test_statement_parser.py`: fixture P&L → expected line items + canonical names.
- `tests/extraction/test_footnote_link.py`: footnote qualifies revenue → `QUALIFIES` edge.
- `tests/extraction/test_contradiction.py`: news contradicting figure → `CONTRADICTS` edge.
- `tests/extraction/test_provenance.py`: every node has source refs.
- `tests/extraction/test_resumability.py`: kill mid-run, restart → completes, no duplicate nodes.
- `tests/extraction/test_embeddings.py`: BGE3 path returns vectors of expected dim; Cohere path used when `USE_COHERE_EMBED=1`.
- `tests/extraction/test_presidio_before_llm.py` (gated by `REQUIRES_AGENTS_08=1`): when policy requires anonymisation before external LLM, Presidio is called on text; fixture from `packages/fany-config/presidio_fixture.py` used when `PRESIDIO_ENABLED=false`.

**Chaos/resilience tests**
- `tests/extraction/test_chaos_resumability.py` (gated by `REQUIRES_CHAOS=1`): linker graph execution is killed mid-run (SIGTERM to container), then restarted. Asserts: LangGraph checkpoint restores state; no duplicate nodes/edges written; run completes successfully.

## Definition of done

Linker run on a multi-document fixture deal produces a connected subgraph with `QUALIFIES`/`CONTRADICTS`/`EXPLAINS` edges and full provenance, consumable by AGENTS_04/06.
