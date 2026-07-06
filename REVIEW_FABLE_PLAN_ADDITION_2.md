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
6. ✅ Bridge + adjustment-log click-through to the evidence panel (the headline
   interaction).
   — **Done:** the bridge. `GET /output/ebitda-bridge/{deal}` now carries each
   step's `adjustment_id` (built from `ctx.bridge`, which also **fixed a
   pre-existing crash** — the endpoint read a non-existent
   `ctx.adjusted_financials`). New `BridgePanel.tsx` renders the waterfall;
   clicking an adjustment step opens the existing `EvidencePanel` (same
   `setEvidenceId` path as flags). BFF route `/bff/output/{deal}/ebitda-bridge`
   (deal-scoped). Tests: output endpoint, BFF scope, 2 vitest.
   — **Resolved as redundant:** the "adjustment-log table click-through" is the
   *same* interaction the bridge already delivers — the bridge makes every
   adjustment number a link to its evidence (`adjustment_id` → `EvidencePanel`).
   A second standalone log table would duplicate that click path for marginal
   gain, so it is deliberately skipped (ponytail). If a richer tabular log is
   wanted later, `GET /deals/{id}/benchmark-context` already returns per-adjustment
   rows with `adjustment_id` to hang it on.
7. ✅ Real pipeline progress from the event bus + portal stage tracker +
   preliminary flags before completion; register the two notification events.
   — **Done:** `analysis.preliminary_ready` (in-app only) + `deal.delta_ready`
   registered in the notifications vocabulary.
   — **Done (portal stage tracker):** `StageTracker.tsx` polls
   `GET /bff/deals/{id}/runs/{run}/progress` (new deal-scoped BFF route →
   `AgentsClient.run_progress` → the existing agents progress snapshot), renders
   an n-of-m stage bar + current stage, and surfaces preliminary flags that click
   through to the evidence panel (PRELIMINARY badge dropped once complete). Wired
   under the run status in Workspace. Tests: 2 BFF (incl. deal-scoping) + 2 vitest.
   — **Done (mid-run emission, closed 2026-07-05):** progress is now emitted
   *while the run executes*, not replayed after. A `progress_sink(run_id, stage,
   **detail)` threads from the agents app through `AgentsRunner.start_run` into
   `RouterGraph`: upstream stages fire once inputs are resolved, and `_dispatch`
   emits one `agents` event per specialist **as it completes**, carrying its
   flags — the first specialist with flags becomes the preliminary answer before
   the run finishes (the M15 gate's assertion). The post-run replay in
   `_emit_progress_and_version` survives only as a fallback for injected stub
   runners. Test: a probe specialist snapshots the tracker mid-run and sees
   `complete=False`, the first specialist's stage event, and PRELIMINARY-badged
   flags. No event bus was needed — the sink is the seam; if the pipeline moves
   to a bus later, the bus consumer calls the same tracker.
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
10. ✅ LLM synthesis for Q&A answers and meeting-pack questions (`judgment`
    category, prompts versioned into the envelope).
    — **Done (Q&A, 2026-07-05):** `LLMSynthesizer` (`fany_graph/qa.py`) runs a
    judgment-category completion over the retrieved quotes with a grounding
    prompt (answer ONLY from the quotes, cite as [n]); any LLM failure or empty
    reply degrades to the extractive quote-stitch — never a fabricated answer.
    Wired as the graph app's default synthesizer when
    `LLM_JUDGMENT_OPENAI_MODEL` is set (fany_llm's own env var for the
    category); injected synthesizers still win. The audit envelope now records
    the model that **actually ran** per answer (`last_model`: "judgment" or
    "extractive-quotes" when the fallback fired) and the prompt version
    (`qa-synth-v1`). 3 tests.
    — **Done (meeting pack):** `llm_question_fn` (`fany_output/generators.py`,
    prompt `meeting-q-v1`) writes one sharp management question per flag via the
    judgment category (en/fr per the pack language); `meeting_pack_pdf(...,
    question_fn=)` falls back to the template per flag on any failure —
    generation quality upgrades the prose, never gates the pack. Env-gated in
    the meeting-pack endpoint the same way. 2 tests.

**P2 — correctness of the economics/scale story**
11. ✅ Sector/size_band on the deal record (kill the env vars);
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
    — **Done (BFF forwarding):** the portal `POST /bff/output/pack` now reads the
    deal's `sector`/`size_band` from analysis defaults — the *same* settings
    source the run reads — via `_benchmark_dims_for` and forwards them to
    `/output/pack?sector=&size_band=`, so the pack's benchmark chip matches the
    deal, not the output env var. A settings fan-out failure degrades to the
    env-var fallback, not an error. Test asserts the forwarded params.
    — **Done (deal-record dims + mode):** `AnalysisVersion` now carries
    `mode`/`sector`/`size_band`, recorded on every run — the append-only version
    log is the deal's system-of-record for its mode + dims (no longer reliant on
    the caller's analysis-defaults). `GET /deals/{id}/mode` exposes the current
    mode; version summaries carry the dims.
    — **Done (conversion stat):** `GET /stats/screening-conversion` →
    `{screened, converted, conversion_rate}` from the version log
    (`VersionStore.conversion_stats`; Postgres SQL override) — the plan's "best
    sales metric". Test asserts 2 screened / 1 converted / 0.5.
    — **Done (corpus-growth metric):** `GET /benchmarks/corpus` →
    `{total_observations, buckets, by_source}` (`BenchmarkStore.corpus_summary`,
    both impls) — the founder/investor moat-size stat. Test asserts the source mix.
    — **Done (admin metrics page, 2026-07-07):** the Admin panel gained a
    "Metrics" section rendering the two stats (conversion % + corpus size with
    source mix). New BFF `GET /bff/admin/metrics` (admin-gated at the BFF since
    agents/rules enforce no roles; each stat degrades to null on a fan-out
    failure so one service's hiccup never blanks the other), minimal
    `RulesClient` + `AgentsClient.screening_conversion`, `RULES_BASE_URL` on
    the portal. 4 BFF tests + 1 vitest.
12. ✅ Harness actually honouring `ScreeningPolicy.llm_category` /
    `run_financial_models`; upgrade path asserting no re-extraction.
    — **Done (llm_category):** `_run_and_record` threads `policy.llm_category`
    through `AgentsRunner.start_run` → `_run_router` → `RouterGraph.run` into the
    router state metadata, and `_dispatch` puts it on each specialist's `context`
    (`context["llm_category"]` = `fast_extract` for screening, `judgment` for
    full). A specialist now reads its tier from context instead of the property
    being dead. 2 tests: a tier-capturing specialist asserts screening→
    `fast_extract` and full→`judgment`.
    — **Done (specialists switch model on the tier):** `BaseSpecialist.judge()`
    now routes to the fast tier when `context["llm_category"] == "fast_extract"`,
    so a screening run's LLM calls hit the cheaper model
    (`LLM_FAST_EXTRACT_OPENAI_MODEL`) regardless of the requested category; a full
    run keeps the specialist's own routing. All specialists route through
    `judge()`, so the single seam covers them. 2 tests
    (`test_specialist_tier.py`).
    — **Done (`run_financial_models` enforcement):** the portal BFF refuses
    `POST /bff/models/{dcf,lbo}` for a screening deal (409, "upgrade to full
    first") — it reads the deal's mode via `AgentsClient.deal_mode` (the version
    log) and applies `ScreeningPolicy.run_financial_models`. Fails open on a
    mode fan-out failure so a legitimate full deal is never blocked. 3 BFF tests.
    — **Done (upgrade no re-extraction, closed 2026-07-05):** the reopened gap
    is fixed with a real server-side carry-over. `upgrade_to_full` now looks up
    the deal's latest screening version, loads that run's stored graph slice,
    and merges it into the upgrade body's slice (`merge_graph_slices`: union of
    nodes keyed by ULID, body wins — a re-sent ULID means the caller
    re-extracted it; edges unioned). The caller therefore only sends documents
    new since the screen; the screened extractions carry over by mechanism, not
    convention. The 10-doc-cap freeze the re-review warned about is avoided two
    ways: the merge is a union (never a default to the capped screen slice),
    and a body-less upgrade still loads the full slice from the graph service
    (no merge attempted). Fails open when the parent run is not in the run
    store. The tautological test was replaced by two that can fail: an upgrade
    posting ONLY a new `bs_graph()` asserts the recorded `document_set_hash`
    equals the pl∪bs union (and ≠ the bs-only hash a no-carry-over
    implementation would produce), and a re-sent node with a changed value
    asserts the body's copy wins over the screened one.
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
14. ✅ MinIO PNG cache + a timing assertion for the <1s evidence gate; automatic
    changed-document detection from `document_set_hash`.
    — **Done (PNG cache, 2026-07-05):** `PageCache` behind the page-render
    endpoint (`fany_audit/trace/pagerender.py`): bounded in-process cache by
    default, `MinioPageCache` when `EVIDENCE_PAGE_CACHE=minio` (warm across
    replicas + restarts; every cache failure degrades to a re-render, never a
    500). Keyed `document/page/adjustment` so highlighted and plain renders
    don't collide. The warm-cache test asserts a repeat click serves the same
    PNG **without touching the PDF** in <1s — the M13 gate, asserted on the
    warm path.
    — **Done (auto changed-doc detection):** each `AnalysisVersion` now records
    `document_type_hashes` (per-doc-type fingerprint of the slice's LineItems:
    ulid|value|source doc, bucketed by statement kind → doc type). A run posting
    `detect_changed_documents: true` diffs its slice's map against the deal's
    latest version to derive `changed_document_types` server-side — the caller
    never says what changed — then the existing blast-radius pruning applies.
    No prior version / identical slice / unknown kinds all degrade to the full
    re-run. Opt-in flag so existing callers (incl. the upgrade path, which must
    not prune) are untouched. 3 tests (only P&L specialists re-run on a revenue
    restatement; full run without a prior version; identical slice re-runs
    everything rather than recording an empty analysis).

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

## 6b. Session log — 2026-07-05 fix pass (remaining slices)

Closed the remaining tractable slices; each ships tests, portal `tsc` clean, no
new `mypy --strict` errors on touched files (the 6 pre-existing portal
`app.py`/`clients.py` errors are untouched legacy).

**Shipped:**
- **Portal stage tracker (P1 #7).** `StageTracker.tsx` polls the run's progress
  snapshot via a new deal-scoped BFF route
  `GET /bff/deals/{id}/runs/{run}/progress` (`AgentsClient.run_progress` →
  existing agents progress endpoint); renders an n-of-m stage bar + current
  stage + preliminary flags that click through to the evidence panel
  (PRELIMINARY badge dropped once complete). Wired under the run status in
  `Workspace.tsx`. `services/portal/.../api/app.py` + `clients.py`,
  `portal/src/lib/bff.ts`. Tests: 2 BFF (incl. deal-scoping) + 2 vitest.
- **Per-deal benchmark dims forwarding (P2 #11).** `POST /bff/output/pack` now
  reads the deal's `sector`/`size_band` from analysis defaults (the same
  settings source the run reads) via `_benchmark_dims_for` and forwards them to
  `/output/pack`, so the pack's benchmark chip reflects the deal — not the
  output service's env-var fallback. Degrades to the env var on a settings
  fan-out failure. `OutputClient.build_pack` gains `sector`/`size_band`. Test in
  `tests/portal/test_settings_bff.py` asserts the forwarded params.
- **Bridge click-through completed (P1 #6).** Marked done: the bridge already
  makes every adjustment number a link to its evidence; a standalone
  adjustment-log table would duplicate that path, so it is deliberately skipped
  (ponytail). `GET /deals/{id}/benchmark-context` already exposes per-adjustment
  rows with `adjustment_id` if a richer table is wanted later.

**Genuinely blocked (need absent seams, not slices):**
- **#7 event-bus mid-run progress / preliminary flags before completion** — the
  harness runs synchronously and replays stages on completion; the portal
  surface is ready to show live stages the moment the pipeline emits mid-run.
- ~~**#12 `run_financial_models` enforcement + upgrade no-re-extraction**~~ —
  since unblocked: the models gate reads the deal's mode from the version log,
  and the upgrade carry-over seam turned out to exist in-service after all
  (the parent screening run's stored `graph_slice` in the run store); both
  shipped, see the #12 note above.
- **#11 dedicated deal-record dims column + admin corpus dashboard**, **#10 LLM
  synthesis (judgment category)**, **#14 MinIO PNG cache + <1s timing gate +
  auto changed-document detection** — each is a feature needing new
  infrastructure (a deal-record store, a judgment-category LLM call, MinIO
  caching + per-version doc-set diffing), not a portal/wiring slice.

## 6c. Re-review — 2026-07-05 (verification pass over the ✅ claims)

Independently re-verified every item marked done against the working tree.

**Confirmed real** (code inspected + tests re-run, full pytest suite green,
portal vitest 19 files / 56 tests green, `tsc --noEmit` clean):
- #12 tier routing: `BaseSpecialist.run` reads `context["llm_category"]` and
  `judge()` reroutes every call to `fast_extract` under a screen
  (`specialists/base.py`); models gate `_require_models_allowed` 409s DCF/LBO
  for screening deals and fails open on fan-out failure (`portal/api/app.py`).
- #11 `AnalysisVersion` carries `mode`/`sector`/`size_band`;
  `GET /deals/{id}/mode`, `GET /stats/screening-conversion`,
  `GET /benchmarks/corpus` all live with both store impls; `seed_corpus` and
  BFF dims-forwarding present.
- #7 `StageTracker.tsx` polls the deal-scoped BFF progress route, renders the
  n-of-m bar and preliminary-flag click-through, wired in `Workspace`.
- #6/#9 `BridgePanel`, `ShareManager`, `OpenFlagsWidget`, meeting-pack button
  all exist and are wired into `Workspace`/`Dashboard`.
- #13 `=Assumptions!C<row>` refs, adjustment-log sheet, watermark footer +
  access timestamp confirmed in `excel_export.py`/`sharing.py`.

**Fixed in this pass:**
- The P0 #4 page-locator work had left `tests/e2e/golden/one_page.txt` stale —
  the full suite was red on `test_one_page_pdf_text_matches_golden` (the
  rendered one-pager now correctly carries `[D1 p.6]` markers + the
  "Source documents" legend; the golden predated them). Verified the drift was
  exactly the intended addition, regenerated with `FANY_REGEN_GOLDEN=1`; suite
  green again.
- Removed stray `scratch_run.py`/`scratch_result.txt` from the repo root.

**Reopened:** the #12 "upgrade no re-extraction" sub-claim (see inline note) —
no mechanism exists and its test cannot fail; #12 downgraded ✅→🟡.

**Re-closed (2026-07-05, later same day):** #12 restored 🟡→✅ — the upgrade
now merges the screening run's stored slice server-side
(`merge_graph_slices` in `services/agents/src/fany_agents/api/app.py`,
union by node ULID, body wins, body-less upgrade unchanged), with two
falsifiable tests replacing the tautological one (see the inline #12 note).

## 6d. Session log — 2026-07-05 (final pass: the last three punch-list items)

Closed the remaining open items — #7 (mid-run emission), #10 (LLM synthesis),
#14 (PNG cache + timing gate + auto changed-doc detection) — details inline in
§5. **The punch list is now fully ✅** (the only deliberate skips, marked in
place, are the live Stripe SKU object, the React admin-dashboard page whose
endpoints are ready, and the assembled-17-service browser E2E).

Files: `fany_agents/{harness/runner,router/graph,api/app,versions}.py`,
`fany_config/analysis_version.py` (+ exports), `fany_graph/{qa,api/app}.py`,
`fany_output/{generators,api/app}.py`, `fany_audit/trace/{pagerender,__init__}.py`,
`fany_audit/api/app.py` (+ `minio` added to audit deps, uv.lock refreshed).
Tests: +12 across agents/graph/output/audit suites. Full pytest suite green
(exit 0); ruff clean on all touched files (incl. one pre-existing F401 removed
in `test_page_render.py`); `mypy --strict` clean on touched files except the
documented pre-existing `return coro` error in `router/graph.py`.

## 6e. Session log — 2026-07-07 (admin metrics page + review)

Closed the last deliberate skip that was actually tractable: the React admin
dashboard page for the #11 metrics (the endpoints were already live). The
Admin panel's new **Metrics** section renders the screened→full conversion
funnel and the benchmark corpus-growth stat; `GET /bff/admin/metrics`
aggregates both upstreams, gated on the admin role at the BFF (neither the
agents nor the rules service enforces roles), with per-metric null degradation
on fan-out failure. New minimal `RulesClient` (first portal→rules seam,
`RULES_BASE_URL`, compose wired), `AgentsClient.screening_conversion()`.

Files: `services/portal/src/fany_portal/{settings,clients,api/app}.py`,
`portal/src/lib/bff.ts`, `portal/src/components/admin/AdminPanel{,.test}.tsx`,
`infra/docker-compose.yml`, `tests/portal/test_admin_metrics_bff.py` (new).
Verification: full pytest suite exit 0; portal vitest green + `tsc --noEmit`
clean; ruff clean on touched files (pre-existing settings.py format drift and
the `clients.py:1683` mypy error predate this pass — confirmed on stash).

Code review of the diff: one PLAUSIBLE low-severity finding — the route makes
two sequential sync httpx calls (30s timeout each) inside an `async def`,
worst-case 60s of event-loop blocking if an upstream hangs. Left as-is: the
sync-client-in-async-route pattern is this BFF's pervasive idiom; patching one
route would be a special case where the real fix is a codebase-wide
async-client migration (tracked as a known ceiling, not a regression).

**Remaining deliberate skips (both genuinely infra-bound):** the live Stripe
SKU object for the screening one-off price, and the assembled-17-service
browser E2E. The punch list is otherwise fully ✅.
