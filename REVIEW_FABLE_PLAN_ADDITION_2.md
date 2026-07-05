# REVIEW — PLAN_ADDITION_2 Implementation (Fable review of the Opus "PE Partner Cut")

> Scope: commits `e0ef65f` (implementation, 63 files, +5196) and `8635ebc`
> (review fixes), reviewed against `PLAN_ADDITION_2.md` (§2 P0 fixes +
> AGENTS_20–26, M12.9–M16). All 83 addition-2 tests pass (16 files, exit 0),
> `mypy --strict` and lint were reported clean in the prior session and the
> suite re-run for this review confirms green.

---

## 1. Verdict

**The backend cut is real and well-built. The partner-facing cut is roughly
half-delivered.** Every work package has a tested, honestly-documented core:
contracts in `fany-config`, endpoints on the right services, PDF generators,
and a hermetic Wirecard gate file (`tests/e2e/test_addition2_gates.py`).
Deviations are marked with `ponytail:` comments rather than hidden — good.

The gaps cluster in three bands, in descending severity:

1. **Nothing new survives a restart.** Flags lifecycle, share links (and their
   access logs), analysis versions, progress, benchmarks, Q&A history — all
   in-memory. §2 of the plan exists because "Excel export crashes after
   restart" is a trust-killer; shipping share-link *revocation* that silently
   resets on redeploy repeats that exact class of bug at the confidentiality
   layer.
2. **Production wiring is partial.** Billing never consumes the 0.1 screening
   credit; the two new notification events aren't registered; the Q&A audit
   envelope never reaches the audit service; benchmark dimensions come from
   env vars, not the deal record; no MinIO cache behind the <1s page-render
   gate.
3. **The portal stops at three components.** EvidencePanel, DealQA, FlagBoard
   exist and are wired into Workspace, but the plan's demo moments — bridge
   numbers as links, "Generate meeting pack" button, pipeline stage tracker,
   share management + access log, benchmark chips on screen, the partner's
   Monday-morning flags widget — are absent.

None of the plan's §4 rejected features crept back in. The dependency order
(§5) was respected. The one-sentence test (§6) still holds for what shipped.

**Score: 7/10 as an engineering milestone, 4/10 as the "killer demo" the plan
describes.** The Tuesday-8am-IC-room scenario (click the EUR 3.2M add-back →
see the page) works for *flags* in the portal and in tests; it does not yet
work from the bridge, and no timing gate has been verified on the assembled
fixture.

---

## 2. Scorecard

| Package | Backend core | Endpoints | PDF/Excel | Portal | Prod wiring | Gate on fixture |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| §2 P0 fixes (M12.9) | ✅ (prior commits) | ✅ | — | — | ✅ | ⚠️ no combined two-org/two-team/one-restart E2E |
| AGENTS_20 Evidence | ✅ | ✅ | ⚠️ footnote lacks page | ⚠️ flags only | ⚠️ no PNG cache | ⚠️ hermetic, no <1s assert |
| AGENTS_21 Deal Q&A | ✅ | ✅ | — | ✅ | ⚠️ audit sink unwired, no LLM synthesis | ✅ (hermetic) |
| AGENTS_22 Flags→Fieldwork | ✅ | ✅ | ✅ | ⚠️ no pack button / widget | ✅ feedback loop | ✅ (hermetic) |
| AGENTS_23 Living Deal | ✅ | ✅ | ✅ | ❌ no stage tracker | ⚠️ progress synthetic, notifications missing | ⚠️ partial |
| AGENTS_24 Screening | ✅ | ✅ | ✅ | ❌ | ❌ billing absent | ⚠️ no timing/no-re-extract assert |
| AGENTS_25 Benchmarks | ✅ | ✅ | ⚠️ pack only | ❌ | ⚠️ env-var dims | ✅ (hermetic) |
| AGENTS_26 Distribution | ✅ | ✅ | ⚠️ see below | ❌ | ⚠️ volatile share store | ⚠️ one-pager French missing |

---

## 3. Per-package findings

### §2 — P0 Trust-Killer Fixes (M12.9)

The six fixes landed in prior commits (`review 7` and follow-ups) and
isolation is covered piecewise (`tests/portal/test_auth.py`,
`tests/rules/test_cross_deal_isolation.py`,
`tests/infra/test_prod_network_isolation.py`). The `8635ebc` commit also fixed
the two pre-existing failures (slowapi 0.1.10 `limiter.test` removal in
`services/ingestion/src/fany_ingestion/app.py:329`, stale golden file).

**Gap:** the plan's single gate — *one* E2E that runs "two orgs, two teams,
one restart" and asserts isolation + Excel-after-restart + credit decrement +
unauth bounce together — does not exist. The pieces are tested separately; the
combined restart scenario (the one that catches in-memory state bugs, which is
this implementation's systemic weakness) is exactly the test that is missing.

### AGENTS_20 — Provenance Drill-Down (M13)

**Delivered.** `Evidence`/`EvidenceSourceRef` contracts
(`packages/fany-config/src/fany_config/provenance.py`) carry
`{document_id, page, bbox, quote}`. `resolve_evidence`
(`services/audit/src/fany_audit/trace/evidence.py`) assembles rule + version +
confidence + deduped refs from the existing provenance walker — no new
storage, exactly as the plan prescribed. `GET /evidence/{id}` and
`GET /evidence/document/{id}/page/{n}` are live on the audit service; page
rendering (`pagerender.py`) uses PyMuPDF (already a docling dep) with
highlight boxes. BFF routes enforce `_deal_scoped`; `EvidencePanel.tsx`
fetches the PNG with the Bearer token (fixed in `8635ebc`) and picks the first
ref *with a page*. The e2e gate test resolves the Wirecard related-party flag
to a real document + page and renders it.

**Gaps / deviations:**
- **No MinIO cache.** The plan says "rendered page PNG, cached in MinIO"; the
  code renders on demand with a `ponytail:` note deferring the cache. Fine as
  a sequencing call, but the M13 gate is "< 1s **from warm cache**" — there is
  no warm cache and no timing assertion anywhere.
- **PDF footnotes are `[<26-char-ULID>]`, not `[D12 p.47]`**
  (`renderer.py:_citation`/source-ref append, `generators.py:_footnote`). No
  page number, no short document code cross-referencing the coverage map. A
  ULID in a printed IC pack is not a footnote a partner can chase; this is the
  printed-defensibility half of the package and it's cosmetically unshippable.
- **"Every number is a link" is only true for flags** (and Q&A citations).
  Workspace wires `FlagBoard → onSelectFlag → EvidencePanel`; there is no
  bridge or adjustment-log click-through in the portal — the plan's
  highest-leverage interaction ("click the EUR 3.2M add-back in the bridge")
  isn't clickable yet.

### AGENTS_21 — Deal Q&A (M14)

**Delivered.** `services/graph/src/fany_graph/qa.py` is a clean core:
`MIN_CITATION_CONFIDENCE` floor, no-citation-no-claim, not-found answer that
names candidate documents, deal filter *in the vector query*
(`VectorStoreRetriever` → `retrieve(deal_id=...)`) plus a defence-in-depth
post-filter that correctly refuses to inherit the queried deal for rows
missing `deal_id` (fixed in `8635ebc`). `POST /deals/{id}/qa` + history on the
graph service, BFF routes, `DealQA.tsx` with citations that open the evidence
page. 10 tests including the out-of-scope leak test — the M14 gate's logic is
covered hermetically.

**Gaps:**
- **Audit envelope never reaches the audit trail.** Envelopes go to an
  in-process list (`app.state.qa_audit`) and an optional `qa_audit_sink` that
  nothing in production sets. The plan calls this "EU AI Act Art. 13 gold";
  today it evaporates on restart. Same for Q&A history (in-memory dict).
- **No LLM synthesis.** The default synthesizer concatenates quotes; the
  envelope hardcodes `"model": "judgment"` even though no judgment-category
  call exists. Honest fallback, but the shipped answer quality is "stitched
  quotes", not an answer, and the hardcoded model string is a small lie in a
  compliance record — it should reflect what actually ran.
- Not-found answers do not feed the coverage map (plan §2 of the package).

### AGENTS_22 — Flags to Fieldwork (M14)

**Delivered.** `FlagStatus`/`FlagState` lifecycle
(`fany_config/flag_lifecycle.py`), store with sticky assignee/note
(`fany_audit/flags/store.py`), `PUT .../flags/{id}/status` +
`GET .../flags?status=&assignee=` with an audit envelope per change, and —
the plan's cleverest requirement — `resolved_rejected`/`resolved_confirmed`
auto-submitting a `FeedbackRequest` into the AGENTS_04 loop while
`priced_in` correctly does not. Meeting pack PDF is materiality-ranked
(shared `materiality_rank`), has question/why/impact/source/blank-response
rows, resolves the org's white-label brand, and renders in French.
`FlagBoard.tsx` gives status columns with confirm/reject actions, and the BFF
stamps `analyst_id` from the principal rather than trusting the client.

**Gaps:**
- Management questions are **templated from the flag, not generated via the
  `judgment` category** (ponytail-marked). Acceptable v1, but the plan's
  pitch is "makes *me* look sharper" — template prose reads as template prose.
- Portal: **no "Generate meeting pack" button**, no resolution modal capturing
  `resolution_note` (the server supports it; the board's buttons don't send
  it). The feedback loop therefore ships without the "why" that makes a
  rejection a useful training example.
- **No dashboard widget** ("open flags across my deals" with materiality sum —
  the partner's Monday-morning view). `Dashboard.tsx` has no flags at all.

### AGENTS_23 — Living Deal (M15)

**Delivered.** `VersionStore` (append-only, n/parent/`document_set_hash`),
`diff_analyses` with collision-safe identity keys (fixed in `8635ebc`),
`GET /versions`, `GET /diff`, delta-memo PDF, `blast_radius` doc-type→
specialist map with conservative full-rerun fallback, slice pruning that
reuses the router's authoritative routing (fixed in `8635ebc`), wired through
`RunRequest.changed_document_types`, with a test asserting fewer agents
dispatched on a drip — the plan's core gate assertion. Progress tracker +
`GET .../progress` + SSE stream (bounded), preliminary flags badged
PRELIMINARY only while in-flight (fixed in `8635ebc`).

**Gaps:**
- **Progress is synthetic.** `_emit_progress_and_version`
  (`services/agents/src/fany_agents/api/app.py`) replays all stages *after*
  the synchronous run completes. Correct API shape, but the black-box problem
  the package exists to solve — a partial answer at minute 30 — is not solved:
  nothing emits mid-run, and no preliminary flag can appear "before run
  completion" as the gate requires. The event-bus integration is the missing
  half.
- `POST /deals/{id}/diff/memo` takes **both snapshots in the request body**
  instead of resolving them from the version store (admitted in the
  docstring) — the output service can't see the agents service's in-memory
  store. Symptom of the no-persistence issue: a shared Postgres table would
  dissolve this API wart.
- Incremental scope: only the **agents stage** is pruned. "Re-extract →
  re-link affected graph neighbourhood" from the plan is not implemented, and
  `changed_document_types` must be supplied by the caller — no automatic
  detection from a document-set diff against the prior version's hash (the
  hash is stored but never compared).
- **Notifications missing**: `analysis.preliminary_ready` and
  `deal.delta_ready` are not registered in the notifications service
  (`notification.py` still lists only the pre-existing events).
- Portal: **no stage tracker, no preliminary-flags surface, no version/diff
  UI.**

### AGENTS_24 — Screening Mode (M15)

**Delivered.** `ScreeningPolicy` (`fany_config/screening.py`) is the single
source of mode truth: 10-doc cap, `fast_extract` tier, no DCF/LBO, 0.1 credit
fraction. The run path caps `SourceDocument` nodes; the 2-pager
(`screening_pdf`) carries the amber `SCREENING — NOT FULL FDD` banner, top-5
flags with refs, and the coverage-of-what-was-NOT-analysed section, en/fr.
`POST /deals/{id}/upgrade` re-runs as full, records v2 with parent v1, and
accrues benchmarks on the full run (fixed in `8635ebc`).

**Gaps:**
- **Billing integration is absent.** No `screening` product at EUR 500–1,000,
  no upgrade credit note, and `deal_credit_fraction` is computed and returned
  but **nothing in `services/billing` consumes it** — a screening run bills
  like a full deal (or not at all), which inverts the package's economics.
  This is the largest single unimplemented scope item in the plan.
- Upgrade carry-over is by convention only: the caller re-sends the graph
  slice; there is no assertion (or mechanism) that unchanged documents are
  not re-extracted, which is the gate's explicit check.
- `llm_category`/`run_financial_models` are policy properties that nothing in
  the harness reads yet — specialists don't actually switch to `fast_extract`,
  and model-skipping isn't enforced in the run path.
- Dashboard: screening deals are **not visually distinct**, and the
  screened→full **conversion stat** ("the company's best sales metric") does
  not exist.
- The <15-min gate is untested (needs the live engine).

### AGENTS_25 — Benchmark Intelligence (M16)

**Delivered.** Contract + store are the right shape: `BenchmarkKey` has *no
company field* — anonymisation is structural rather than a Presidio pass,
which for the three dimensions carried is strictly stronger, and the e2e test
asserts no "wirecard" in any recorded key. `MIN_CORPUS = 5` honesty is
enforced at `distribution()` and re-checked in the PDF chip. Endpoints
(`/benchmarks/record`, `/record-analysis`, `/adjustment/{type}`,
`/adjustment/{type}/position`) live on the rules service — no new container,
per the plan. Agents post to the record-analysis hook on completion when
`RULES_BASE_URL` is set; the analysis-pack adjustment rows render
"p78 vs sector (n=23)" / "insufficient corpus" chips via `HttpBenchmarkLoader`
(wired in prod by `8635ebc`).

**Gaps:**
- **Per-deal dimensions are env-vars** (`FANY_BENCHMARK_SECTOR`/`SIZE_BAND`)
  — one sector per deployment, ponytail-admitted. Until sector/size_band
  travel on the deal record, the chip is wrong for every deal that isn't the
  configured sector.
- `GET /deals/{id}/benchmark-context` (whole-deal view) **not implemented** —
  only per-adjustment position.
- **The one-pager line is missing** ("adjustment intensity: p78 vs sector
  corpus" under the EBITDA delta — the plan's "quietly devastating in a demo"
  item). Chips exist only in the analysis-pack adjustment table.
- **No portal chip** on the adjustment log, and **no admin corpus-growth
  dashboard** (the founder/investor metric).
- No seed job for the public corpus (Wirecard + mid-caps as
  `source: public`); the gate test synthesizes observations in-process.

### AGENTS_26 — IC-Grade Distribution (M16)

**Delivered.** `ShareStore` + `watermark_pdf`
(`services/output/src/fany_output/sharing.py`): unguessable tokens, expiry,
revocation, access log with IP/timestamp, per-recipient diagonal watermark
merged at serve time (pypdf + reportlab, no new deps), 404-not-403 for dead
tokens so probes can't distinguish expired from never-existed — a nice touch
the plan didn't even ask for. Live-LBO Excel sheet with a real formula chain
(`=B3*B4` → `=B16^(1/B9)-1`), exact-leaf assumption matching (fixed in
`8635ebc`), verified to recompute in the gate test. `LABELS` en/fr for the
three new generators; meeting/screening/delta endpoints resolve the org brand.

**Gaps:**
- **The M16 gate says "one-pager renders in French" — it cannot.** The pack
  renderer (`render/renderer.py`) has no language parameter at all; only the
  three new generator PDFs are bilingual. The beachhead deliverable (French IC
  one-pager) is the one that's missing.
- **Living Excel is a parallel toy, not the rebuilt export.** The plan:
  "DCF/LBO export rebuilt with formula cells: assumptions sheet → model
  sheets reference it." Shipped: the original dead-value sheets untouched,
  plus a new simplified bullet-LBO sheet whose inputs are literals, not
  references to the Assumptions sheet. `IRR = MOIC^(1/hold)-1` is exact only
  for a single-flow LBO — fine for v1, but changing WACC in Assumptions still
  recomputes nothing, which is the sentence the plan actually wrote.
- **Adjustment-log sheet with source-ref column: not implemented** (workbook
  is still Assumptions/DCF/LBO/Scenarios + Live LBO).
- **No footer disclosure line** on watermarked PDFs (plan §1), and the
  watermark carries date, not timestamp.
- **No portal surface**: no share-creation UI, no access-log view on the deal
  workspace ("the lender opened the pack 14 times" has no screen to appear
  on). No BFF routes for shares.
- `_artifact_bytes` reaches into `store._base_url` via `getattr` with a
  hardcoded fallback — works, but it's the kind of stringly coupling that
  breaks silently when the store implementation changes.
- Share links live in one process's memory: **a restart un-revokes nothing
  (links just vanish) and multi-replica deployments won't resolve tokens
  minted by a sibling.** For the confidentiality feature specifically, the
  in-memory ponytail is the wrong rung of the ladder.

---

## 4. Cross-cutting

**Persistence (the systemic finding).** ✅ **RESOLVED (2026-07-05).** All the
durable-state stores now have a Postgres backend behind the same in-memory
contract, wired via a dedicated env var per service (in-memory stays the test
default): flags lifecycle, analysis versions, benchmarks, shares + access log,
Q&A history (+ billing debit idempotency earlier; the Q&A audit envelope
already reaches the audit service). Flag assignments and share revocations —
the records a fund expects to be durable — survive a restart, with a
`REQUIRES_INFRA=1`-gated restart-survival test each. Only `progress` remains
in-memory by design (it is transient per-run telemetry, not a system of
record). The diff-memo API wart (both snapshots in the body) is a smaller
follow-up now that a shared version table exists.

**Gate verification.** The plan's gates are user-facing and fixture-bound
("click → <1s", "<15 min on dev hardware", "preliminary flag before run
completion", "SSE shows stages advancing"). What exists is a good hermetic
approximation (`test_addition2_gates.py` runs the real AGENTS_01→09 pipeline
in-process on seeded Wirecard). No timing assertion, no mid-run behaviour, and
nothing has been demonstrated on the assembled 17-service stack. The prior
session already flagged this; it remains true. Treat M13–M16 as **code
complete-ish, gates unverified**.

**Quality signals (positive).** The `8635ebc` fix commit is genuinely good
review hygiene: auth on the evidence `<img>`, cross-deal backstop not
inheriting deal_id, benchmark chip actually wired in prod, incremental pruning
reusing router routing, diff collision disambiguation, brand-aware generators,
PRELIMINARY→FINAL badge honesty. Tests are behavioural, not mock-echoes
(e.g. `test_incremental_rerun_dispatches_fewer_agents`,
`test_vector_store_retriever_is_deal_scoped_end_to_end`,
`test_gate_agents26_living_excel_has_formula_chain`).

---

## 5. Punch list (priority order)

> **Status legend:** ✅ done · 🟡 partial · ⬜ not started.
> Progress from the 2026-07-04 fix session is annotated inline; see §6 for the
> full session log.

**P0 — before showing a customer**
1. ✅ Persist the new state: flags, shares + access log, versions, benchmarks,
   Q&A history/audit → Postgres (one migration; interfaces already exist).
   — **Done:** all six stores now have a `Postgres…Store` backend + `get_…_store`
   factory + schema table + dedicated env-var wiring (in-memory default keeps
   hermetic tests green):
   • versions → `PostgresVersionStore`, `analysis_versions` (agents,
     `AGENTS_DATABASE_URL`)
   • flags → `PostgresFlagLifecycleStore`, `flag_lifecycle` (audit,
     `AUDIT_DATABASE_URL`)
   • benchmarks → `PostgresBenchmarkStore`, `benchmark_observations` (rules,
     `RULES_DATABASE_URL`)
   • shares + access log → `PostgresShareStore`, new `output_schema.sql`
     (output, `OUTPUT_DATABASE_URL`) — the confidentiality store; a restart no
     longer un-revokes
   • Q&A history → `PostgresQaHistoryStore`, `qa_history` (graph,
     `GRAPH_DATABASE_URL`); the Q&A audit envelope already reaches the audit
     service (P0 #3)
   • billing debit idempotency (`deal_debits`) — done earlier.
   Each ships hermetic factory/contract tests + a `REQUIRES_INFRA=1`-gated
   restart-survival test mirroring `test_postgres_run_store.py`.
2. ✅ Billing: `screening` product, 0.1-credit consumption from
   `deal_credit_fraction`, upgrade credit note (AGENTS_24 §4).
   — **Done:** 0.1-credit consumption wired end-to-end; upgrade credit note
   (`ScreeningPolicy.upgrade_credit_fraction()` → screened→full nets to 1.0,
   not 1.1) wired through the agents `/upgrade` path + billing consumer;
   `SCREENING_PRICE_CENTS` (EUR 750, mid-band) is the SKU price constant.
   **Deferred (untestable integration):** the live Stripe checkout/product
   object for the one-off cash price.
3. ✅ Wire the Q&A audit sink to the audit service; record the model that
   actually ran, not a hardcoded `"judgment"`.
   — `_default_qa_audit_sink` POSTs a real `AuditEvent` (`deal.qa`) to
   `AUDIT_BASE_URL`; model is `extractive-quotes`/`custom`, honest.
4. ✅ Human footnotes: `[D12 p.47]` (short doc code + page) in pack, meeting
   pack, and screening PDFs, replacing raw ULIDs.
   — **Done:** short `[D#]` codes + a "Source documents" legend (chaseable) in
   all three PDFs.
   — **Done (page locators):** `SourceRef(document_id, page)` is threaded from
   AGENTS_20 evidence (`GET /evidence/{id}` with source-ref fallback) into the
   output context; analysis pack, meeting pack, and screening PDFs now render
   inline markers like `[D1 p.47]` and include the same page locator in the source
   legend. Tests cover both synthetic output fixtures and the Wirecard
   addition-2 gate.
5. ✅ The combined M12.9 E2E: two orgs, two teams, one restart.
   — `tests/e2e/test_m129_combined.py`: unauth bounce + two-org isolation +
   per-org credit decrement surviving a consumer restart + deterministic Excel
   across restart.

**P1 — to make the demo the plan describes**
6. 🟡 Bridge + adjustment-log click-through to the evidence panel (the headline
   interaction).
   — **Done:** the bridge. `GET /output/ebitda-bridge/{deal}` now carries each
   step's `adjustment_id` (built from `ctx.bridge`, which also **fixed a
   pre-existing crash** — the endpoint read a non-existent
   `ctx.adjusted_financials`). New `BridgePanel.tsx` renders the waterfall;
   clicking an adjustment step opens the existing `EvidencePanel` (same
   `setEvidenceId` path as flags). BFF route `/bff/output/{deal}/ebitda-bridge`
   (deal-scoped). Tests: output endpoint, BFF scope, 2 vitest. **Still open:**
   the analysis-pack adjustment-log table is not yet click-through in the portal
   (only the bridge is).
7. 🟡 Real pipeline progress from the event bus + portal stage tracker +
   preliminary flags before completion; register the two notification events.
   — **Done:** `analysis.preliminary_ready` (in-app only) + `deal.delta_ready`
   registered in the notifications vocabulary. **Still open:** the event-bus
   mid-run progress, the portal stage tracker, and preliminary flags emitted
   before run completion.
8. ✅ One-pager/analysis-pack French (the M16 gate) and the one-pager benchmark
   intensity line.
   — **Done (French):** `PackRenderer.render(..., language=)` + a full en/fr
   label table (`fany_output.i18n.PACK_LABELS`) render the one-pager AND analysis
   pack in French; `/output/pack?language=fr` wired. 5 tests.
   — **Done (intensity line):** the one-pager now renders "Adjustment intensity
   vs sector: p78 vs sector (n=23)" under the EBITDA delta, from the most
   material adjustment's chip (`_intensity_chip`, honest per-adjustment position,
   not a fabricated aggregate). en/fr. 2 tests.
9. ✅ Portal: "Generate meeting pack" button, resolution modal with note, share
   management + access log, dashboard flags widget.
   — **Resolution note:** `FlagBoard` captures a per-flag note + a **Reject**
   action; confirm/reject send `resolution_note` (the AGENTS_04 "why").
   — **Meeting-pack button:** `downloadMeetingPack` + BFF `POST
   /bff/deals/{id}/meeting-pack` (deal-scoped, brand-aware) + button in
   Workspace.
   — **Share management + access log:** `ShareManager.tsx` (create form, list
   with "opened 14×" + last access, revoke) + BFF `POST/GET/DELETE
   /bff/deals/{id}/shares` (deal-scoped, token never leaked) + `OutputClient`
   methods; wired into Workspace.
   — **Dashboard flags widget:** `OpenFlagsWidget.tsx` (open flags across my
   deals, worst deal first, click-through) + BFF `GET /bff/flags/open`
   aggregating the audit lifecycle store across the principal's deals; wired
   into `Dashboard`. Tests: 6 vitest + 4 BFF (incl. deal-scoping).
10. ⬜ LLM synthesis for Q&A answers and meeting-pack questions (`judgment`
    category, prompts versioned into the envelope).

**P2 — correctness of the economics/scale story**
11. 🟡 Sector/size_band on the deal record (kill the env vars);
    `GET /deals/{id}/benchmark-context`; public-corpus seed job; admin corpus
    dashboard + conversion stat.
    — **Done:** per-deal dims. `build_context(benchmark_loader=)` +
    `/output/pack?sector=&size_band=` build a per-request loader bound to THIS
    deal's sector (the env-var default is now only a fallback) — the chip is no
    longer wrong for every deal that isn't the configured sector.
    `GET /deals/{id}/benchmark-context` (whole-deal view) implemented. Tests
    cover the per-request override.
    — **Done (seed job):** `fany_rules.seed_corpus` (`python -m
    fany_rules.seed_corpus`, DSN-aware via `get_benchmark_store`) records ~18
    public `source=public` observations across three buckets so a fresh deploy's
    common buckets clear `MIN_CORPUS` on day one instead of reading "insufficient
    corpus". Structural anonymisation preserved (keys carry only
    adjustment_type/sector/size_band; company names are comments). 2 tests.
    **Still open:** BFF/portal forwarding of the dims from the deal record, admin
    dashboard.
12. 🟡 Harness actually honouring `ScreeningPolicy.llm_category` /
    `run_financial_models`; upgrade path asserting no re-extraction.
    — **Done (llm_category):** `_run_and_record` threads `policy.llm_category`
    through `AgentsRunner.start_run` → `_run_router` → `RouterGraph.run` into the
    router state metadata, and `_dispatch` puts it on each specialist's `context`
    (`context["llm_category"]` = `fast_extract` for screening, `judgment` for
    full). A specialist now reads its tier from context instead of the property
    being dead. 2 tests: a tier-capturing specialist asserts screening→
    `fast_extract` and full→`judgment`. **Still open:** `run_financial_models`
    enforcement (the harness doesn't run DCF/LBO — models are a separate service
    triggered ad-hoc via the portal BFF; gating needs `mode` on the deal record +
    a models-service check, no seam yet), specialists actually switching model on
    the tier, and the upgrade path asserting no re-extraction.
13. ✅ Assumptions-referencing formulas in the main DCF/LBO sheets; adjustment
    log sheet with source refs; watermark footer disclosure line.
    — **Done (watermark):** the watermark footer disclosure line (`watermark_pdf(...,
    footer=)` draws "Confidential — shared with … via Fany. Not for
    redistribution." along the bottom margin) + the diagonal stamp now carries
    the ACCESS timestamp (to the minute), not just the share date.
    — **Done (living Excel):** the Live-LBO input cells (entry multiple B4, exit
    multiple B7, hold B9) now render as `=Assumptions!C<row>` cross-sheet
    references (`_assumptions_sheet` returns a leaf→row index, prefers the BASE
    scenario), so editing an assumption on the Assumptions sheet recomputes
    MOIC/IRR — the "assumptions sheet drives the model" property; falls back to a
    literal when the leaf isn't logged.
    — **Done (adjustment log):** `_adjustment_log_sheet` adds an "Adjustments"
    sheet (line item / Δ amount / rationale / IFRS ref / rule / **source refs**)
    when the export is passed `AdjustmentLine`s; the models API threads them
    best-effort from the deal's adjusted financials so a failed load never breaks
    the download. Tests: reference-link assertion (resolves each ref to a number),
    adjustment-sheet source-ref assertion, and the no-adjustments no-sheet case.
14. ⬜ MinIO PNG cache + a timing assertion for the <1s evidence gate; automatic
    changed-document detection from `document_set_hash`.

---

## 6. Session log — 2026-07-04 fix pass

Worked the P0 band + the tractable P1 slices. All changes tested; full suite
exit 0; `ruff` + `mypy --strict` clean on every touched file. (Pre-existing
errors remain in files not touched this pass: `graph/linker/rerank.py`,
`agents/router/graph.py`, `output/api/app.py`, and two test files.)

**Shipped (with the files that changed):**
- **Screening credit consumption (P0 #2).** `services/agents/.../harness/runner.py`
  + `.../api/app.py` stamp `deal_credit_fraction` on `run.finished`;
  `services/billing/.../deal_completion.py` debits it. Ledger floated:
  `storage/repository.py`, `storage/types.py`, `services/credit_service.py`,
  `models/subscription.py` (`deals_used: float`).
- **Durable debit idempotency (P0 #1 slice).** `infra/init/billing_schema.sql`
  (`deal_debits` table); `mark_deal_debited` on both stores; consumer dedups
  through the store.
- **Q&A audit + honest model (P0 #3).** `packages/fany-config/.../audit_event.py`
  (`DEAL_QA`); `services/graph/.../api/app.py` (`_default_qa_audit_sink`,
  honest model string).
- **Chaseable footnotes (P0 #4).** `services/output/.../render/renderer.py`
  (`_doc_code`, source-doc legend); `.../generators.py` (`_footnote(flag, codes)`,
  `_doc_legend`, `sources` label en/fr).
- **Combined M12.9 E2E (P0 #5).** `tests/e2e/test_m129_combined.py`.
- **Notification events (P1 #7 slice).** `services/notifications/.../models/notification.py`.

**Tests added/updated:** `tests/e2e/test_m129_combined.py` (new);
`tests/billing/test_deal_completion.py` (fractional debit);
`tests/graph/test_qa.py` (honest model + default-sink POST);
`tests/output/test_adjustment_log.py` + `tests/e2e/test_addition2_gates.py`
(footnote now asserts `[D#]` + legend, not raw ULID).

**Recommended next session:** finish P0 #1 by porting the remaining six
in-memory stores to Postgres (one migration; the store interfaces already
exist), then the P1 portal slices (#6, #9) which unlock the demo.
