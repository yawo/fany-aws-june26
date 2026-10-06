# Fany — Plan Addition 2: The PE Partner Cut

> Extends `PLAN.md` and `PLAN_ADDITION_1.md`. Written from the chair of the buyer:
> a Partner/VP at a EUR 500M–3B AUM fund who runs 8–15 deals a year and personally
> signs the FDD invoice. `ENHANCEMENTS_1.md` and `FULL_REVIEW_7.md` cover engineering
> hygiene; this document covers **what makes me pay, what makes me champion this
> internally, and what would make me kill the vendor relationship in week one**.
>
> Work packages: `AGENTS_20`–`AGENTS_26`. Milestones: M13–M16.

---

## 1. The Partner's Verdict

The architecture is right. The adjusted-financials thesis is right. But as the buyer,
here is the uncomfortable truth: **I do not buy an analysis engine. I buy the ability
to defend a number in front of my Investment Committee.** Everything below is ranked
by how directly it serves that moment — Tuesday 8am, IC room, a Managing Partner asks
"where does this EUR 3.2M add-back come from?" and I have four seconds to answer.

What the current plan gets right:
- Adjustment log with rule + confidence. This is the product.
- EBITDA bridge waterfall. The only chart the IC actually reads.
- Audit trail JSON. I will never read it; my compliance officer will love that it exists.

What the current plan is missing — the gap between "impressive demo" and "killer app":

| # | Gap | Why it loses the deal |
| :-- | :-- | :-- |
| 1 | No click-through from any number to its source page | If I can't verify one number in 10 seconds, I re-verify everything, and then why did I pay you? |
| 2 | Black-box 24–72h pipeline | I uploaded a data room Friday. Silence until Monday is how internal champions die. |
| 3 | No "what changed" when the data room drips new documents | Data rooms are never complete on day one. Re-running from scratch and diffing PDFs by eye is my current life. |
| 4 | Red flags end at "recommended verification step" — then nothing | Flags without a workflow are a to-do list I now owe someone. Turn them into my management-meeting script. |
| 5 | No cheap screening tier | I look at 50 targets to close 3. The EUR 4.5–38K product only serves the 10 I already like. |
| 6 | The data moat is invisible to me | "After 200 deals we'll have benchmarks" is your moat. Show me *my* deal against the dataset and it becomes my reason to stay. |
| 7 | Reports are naked PDFs | Deal documents leak. Watermarks, expiring links, and access logs are table stakes when I send the pack to lenders. |

And the fixes that must land before any of this matters (§2): a partner who clicks
"Export to Excel" and gets a 500, or discovers another fund's deal in his dashboard,
does not give you a second meeting. Ever.

---

## 2. P0 — Trust-Killer Fixes (before any new feature)

These are already identified in `FULL_REVIEW_7.md`; this section re-ranks them by
commercial blast radius, not CVSS. **Total effort ≈ 2 days. Nothing in §3 ships before
these.**

| Rank | Fix | Source | Partner-eye consequence if shipped broken |
| :-- | :-- | :-- | :-- |
| 1 | Cross-tenant dashboard leak (org A sees org B's deals) | FR7 P1 | Existential. PE confidentiality is the business. One screenshot of a rival's deal ends the company, possibly in court. |
| 2 | Excel export crashes after service restart (`model_validate` on dataclass) | FR7 MOD-1 | The PRD says Excel export "builds trust faster than any feature". A crash here builds distrust faster than any feature. |
| 3 | BFF unauthenticated by default; SAML signatures unverified | FR7 P0 | My CISO's one-page vendor checklist fails on line one. No pilot. |
| 4 | Billing credits never consumed (`org_id` missing in events) | FR7 P1 | I will not report this bug. I will quietly run 30 free deals. Revenue = 0. |
| 5 | Team filter dead code | FR7 P1 | Conflict walls between deal teams are a regulatory expectation inside a fund, not a nice-to-have. |
| 6 | Per-deal pricing alignment (SaaS tiers → EUR 4.5–38K per-deal + retainer credits) | ENH F10 | The PRD Session 4 model is what my budget authority can approve without procurement. Monthly SaaS tiers trigger a procurement process — the exact thing the beachhead strategy avoids. |

Gate: all six verified by an E2E test that runs as **two orgs, two teams, one restart**
— cross-tenant isolation holds, Excel opens after restart, credits decrement, unauth
requests bounce.

---

## 3. Killer Features — Work Packages

### AGENTS_20 — Provenance Drill-Down: "Show Me Why" (M13)

**The single highest-leverage feature in this document.**

Partner rationale: Fany's whole pitch is *auditable*. Today auditable means "there is
a JSON file". For me, auditable means: I click the EUR 3.2M lease-capitalisation
add-back in the bridge, and in under one second I see (a) the rule that fired and its
version, (b) the extracted source sentence, (c) **the actual page of the actual PDF
with the source region highlighted**. That interaction, demonstrated live on Wirecard,
closes the sale by itself. It converts "AI tool" into "junior analyst whose work I can
check", which is the mental model that unlocks my wallet.

The data already exists — audit trail envelopes carry `source_refs[]`, Docling emits
page/bbox provenance. This package wires it to the UI; it is plumbing, not research.

**Scope**:
1. `source_refs[]` must carry `{document_id, page, bbox?, quote}` end-to-end:
   Docling extraction → graph nodes → agent adjustments → audit envelope. Anywhere a
   ref is dropped today is a bug to fix, not a schema to invent.
2. Evidence API (`audit` service):
   ```
   GET /evidence/{adjustment_id}         # rule, version, confidence, source_refs[]
   GET /evidence/document/{doc_id}/page/{n}   # rendered page PNG + highlight boxes
   ```
3. Portal: every number in the bridge, adjustment log, and flags report is a link.
   Click → right-side evidence panel: rule card on top, highlighted source page below.
   PDF page rendering server-side (pdf page → PNG, cached in MinIO); no PDF.js
   spelunking in the browser for v1.
4. PDF output: each adjustment line gets a footnote `[D12 p.47]` cross-referencing the
   data room coverage map. The printed pack must carry the same defensibility as the
   portal.

**Gate (M13)**: On the Wirecard fixture, click the third-party-acquirer flag → the
actual 2017 annual report page renders with the relevant footnote highlighted, in
< 1s from warm cache. PDF pack shows matching footnote refs.

---

### AGENTS_21 — Deal Q&A: "Ask the Data Room" (M14)

Partner rationale: In 2026 I expect to interrogate documents in plain language — my
associates already paste things into chatbots, which is precisely the compliance
nightmare Fany should replace. The differentiator is not chat; it is **chat where
every sentence carries a citation into AGENTS_20's evidence panel, and every Q&A is
logged in the audit trail**. "What did the auditor say about receivables
recoverability?" answered with two cited footnotes beats an hour of Ctrl+F in a
600-page annual report. This feature gets daily use — and daily use is what makes the
renewal conversation trivial.

**Scope**:
1. New endpoint on `graph` service (the retrieval stack — pgvectorscale + FalkorDB +
   reranking — already exists; this is a new consumer, not new infrastructure):
   ```
   POST /deals/{deal_id}/qa        # {question} → {answer, citations[{doc_id, page, quote}], confidence}
   GET  /deals/{deal_id}/qa/history
   ```
2. Answer synthesis via `judgment` LLM category. **Hard rule: no citation, no claim.**
   If retrieval confidence is low, the answer says "not found in the data room —
   documents that might contain this: X, Y" (which feeds the coverage map).
3. Scope guard: retrieval strictly filtered to the deal's document set. A question on
   deal A must be physically unable to retrieve deal B chunks (org + deal filter in
   the vector query, not post-filter).
4. Every Q&A emits an audit envelope (question, answer, citations, model, rule/prompt
   version). This is EU AI Act Art. 13 gold and it accumulates into the data moat.
5. Portal: chat panel inside the deal workspace. Citations are AGENTS_20 links.

**Gate (M14)**: On Wirecard, "What is the third-party acquiring exposure?" returns an
answer citing the correct filing pages; the citation click opens the evidence panel;
the exchange appears in the audit trail; a deliberately out-of-scope question ("what
about deal X?") returns nothing from other deals.

---

### AGENTS_22 — From Flags to Fieldwork: Verification Tracker + Management Meeting Pack (M14)

Partner rationale: A red flag is not a deliverable; it is homework. What I actually do
with flags: assign them, chase them in the management session, and mark them resolved
or priced-in before IC. Today Fany dumps flags and walks away. Close the loop and Fany
stops being a report vendor and becomes **where the diligence happens** — that is the
workflow lock-in moat (PRD Moat 3) made real, and it feeds the practitioner feedback
loop (Moat 2) as a by-product, because every resolution is a labelled training example.

The management meeting pack is the sleeper hit: walking into a management session with
a ranked, source-referenced question list makes *me* look sharper. Features that make
the buyer personally look good sell themselves internally.

**Scope**:
1. Flag lifecycle on the existing flags model (`audit`/`agents` services):
   `open → assigned → in_review → resolved(confirmed | rejected | priced_in) `, with
   `assignee`, `resolution_note`, `resolved_at`. Status changes emit audit envelopes
   and feed the AGENTS_08 → AGENTS_04 feedback pipeline (a rejected flag *is* rule
   feedback — one mechanism, two products).
   ```
   PUT  /deals/{deal_id}/flags/{flag_id}/status
   GET  /deals/{deal_id}/flags?status=open&assignee=me
   ```
2. Management meeting pack generator (`output` service):
   ```
   POST /deals/{deal_id}/meeting-pack   # → PDF
   ```
   For each open flag above a materiality threshold: the question to ask management
   (generated, `judgment` category), why it's being asked (one line), the source ref
   (AGENTS_20 footnote), estimated impact, and a blank "management response" box.
   Ordered by materiality. 3–6 pages, not 40.
3. Portal: flag board (columns = status) in the deal workspace; "Generate meeting
   pack" button; resolution modal writes the feedback record.
4. Dashboard widget (extends AGENTS_12): "Open flags across my deals" with materiality
   sum — the partner's Monday-morning view.

**Gate (M14)**: On the Wirecard fixture: assign a flag, generate a meeting pack PDF
containing a management question sourced from the related-party flag with correct
footnote, resolve the flag as `confirmed`, and observe a feedback event reach the
rules service with the rule version incrementing per the AGENTS_04 contract.

---

### AGENTS_23 — Living Deal: Incremental Re-Run + "What Changed" Diff + Pipeline Progress (M15)

Partner rationale: No data room is ever complete. The seller's advisor drips documents
for six weeks; the worst ones arrive last, on purpose. Today's design implies a full
re-run and manual comparison — that is exactly the drudgery I'm paying to eliminate.
The killer workflow: 40 new documents land Thursday, Fany reprocesses **only what
changed**, and Friday I read a one-page delta memo: *"Adjusted EBITDA moved from
EUR 14.2M to EUR 12.9M. Cause: new lease schedule (D-58) triggered rule
CFI-LEASE-04. Two new flags. One prior flag resolved by disclosure."* That memo is
worth more to me than the original report, because it lands mid-negotiation when
price is moving.

Second half of the same trust problem: the pipeline is a black box while running.
Between upload and output I need a progress view and, within ~30 minutes, a
**preliminary flags** read clearly marked as provisional. Silence is where champions
lose faith; a partial answer at minute 30 is how Fany feels fast even when the full
pack takes 24h.

**Scope**:
1. Snapshot versioning: each pipeline run produces `analysis_version` (n, parent,
   document_set_hash, created_at). The adjusted-financials contract and flags are
   stored per version (append-only; the audit trail already implies this — make it
   queryable).
2. Incremental orchestration (`agents` harness): new/changed documents → re-extract →
   re-link affected graph neighbourhood → re-run only specialist agents whose input
   set intersects the changed nodes. Fall back to full re-run when the blast radius
   exceeds a threshold — correctness beats cleverness.
   `# ponytail: blast-radius heuristic = document-type → agent map; graph-reachability pruning when the map proves too coarse`
3. Delta engine + memo:
   ```
   GET  /deals/{deal_id}/versions
   GET  /deals/{deal_id}/diff?from=v1&to=v2   # structured: adjustments added/removed/changed, flags opened/closed, metric deltas
   POST /deals/{deal_id}/diff/memo            # 1-page PDF, same layout family as the one-pager
   ```
4. Pipeline progress: per-stage status events (ingested n/m, extracted, linked, agent
   x/5, outputs) on the existing event bus →
   `GET /deals/{deal_id}/runs/{run_id}/progress` + SSE; portal renders a stage tracker
   in the deal workspace. Preliminary flags surface as soon as the first specialist
   completes, watermarked **PRELIMINARY** in UI and any early export.
5. Notifications (wires into ADDITION_1 §15): `analysis.preliminary_ready`,
   `analysis.completed`, `deal.delta_ready`.

**Gate (M15)**: Wirecard run v1 completes; add the 2018 filings as a drip; v2 run
reprocesses only new documents (assert agent invocations < full run); diff endpoint
shows the EBITDA delta and new flags; delta memo PDF renders; progress SSE shows
stages advancing and a preliminary flag appears before run completion.

---

### AGENTS_24 — Screening Mode: The Top of My Funnel (M15)

Partner rationale: I screen ~50 targets a year and deep-dive ~10. The current product
only exists for the 10. Give me a **EUR 500–1,000 screening tier**: teaser + 2–3 years
of statements in, and within the hour I get a two-page red-flag scan and a
provisional QoE rating with an explicit coverage disclaimer. Two effects: (a) Fany
enters my workflow at first contact with a target, before your competitors are even
in the room; (b) your adjustment dataset — the primary moat — accumulates at 5× the
deal velocity, which is exactly what PRD Session 3 says to optimise for ("pricing
strategy in year one should prioritise deal volume over margin"). This is not a new
engine; it is the existing pipeline with a document-count cap, the `fast_extract`
LLM tier, and an honest output.

**Scope**:
1. `deal.mode = 'screening' | 'full'`. Screening: cap ≤ 10 documents, skip
   cross-document linker depth passes, all five specialists run in fast mode
   (`fast_extract` category), no DCF/LBO.
2. Output: 2-page PDF — provisional signal, top-5 flags with source refs, QoE
   rating marked **SCREENING — NOT FULL FDD**, and the coverage map showing exactly
   what was *not* analysed (the disclaimer that protects both parties, prominently).
3. One-click upgrade: `POST /deals/{deal_id}/upgrade` → mode=full; screening
   documents, extractions, and flags carry over into the full run (an AGENTS_23
   incremental run, mode-upgrade flavoured). Screening fee credited against the full
   engagement — the pricing hook that makes screening a free option on future revenue.
4. Billing (extends AGENTS_16): `screening` product at EUR 500–1,000; upgrade credit
   note; screening consumes a fractional deal credit (0.1) under retainers.
5. Dashboard: screening deals visually distinct in the pipeline widget; conversion
   stat (screened → full) on the admin panel — that number is the company's best
   sales metric.

**Gate (M15)**: A 6-document fixture in screening mode completes in < 15 min on dev
hardware, renders the 2-pager with disclaimer and coverage map; upgrade endpoint
converts it and the subsequent full run reuses screening extractions (assert no
re-extraction of unchanged docs); billing shows 0.1 credit then upgrade credit.

---

### AGENTS_25 — Benchmark Intelligence: Show Me the Moat (M16)

Partner rationale: The proprietary adjustment dataset is Fany's primary moat, but as
designed it is invisible to the customer until year three. Surface it from deal one:
on my adjustment log, next to the lease add-back, show *"typical for sector: 8–14% of
EBITDA (n=23 deals) — this target: 19%"*. Even at n=8 with honest small-sample
labelling, context is the difference between an adjustment I trust and one I
re-derive. And strategically: every benchmark shown on screen is a switching cost —
leaving Fany means going back to adjusting numbers in a vacuum. This turns the moat
from a pitch-deck slide into a renewal argument I make to myself.

Cold-start honesty: seed the corpus with the PRD's own prescription — Wirecard, the
SEC-restatement mid-caps, the Euronext IFRS filers — labelled `source: public`. Client
deals accumulate as `source: engagement` (anonymised: sector, size band, geography —
never names; Presidio pass before any benchmark write).

**Scope**:
1. Benchmark store (Postgres, `rules` or new thin `benchmarks` service — prefer
   extending `rules`, no new container): per adjustment-type × sector × size-band:
   distribution stats (p25/p50/p75, n). Written on every completed analysis version;
   anonymisation enforced at write time, not read time.
2. ```
   GET /benchmarks/adjustment/{type}?sector=&size_band=   # distribution + n
   GET /deals/{deal_id}/benchmark-context                  # this deal's adjustments vs corpus
   ```
3. Surfacing: adjustment log rows get a benchmark chip (portal + analysis-pack PDF):
   percentile position, n, corpus source mix. **n < 5 → show "insufficient corpus"
   — never fake statistical confidence to a numerate buyer.**
4. One-pager: a single line under the EBITDA delta — "adjustment intensity: p78 vs
   sector corpus (n=23)". Quietly devastating in a demo.
5. Admin panel: corpus growth dashboard (deals ingested, benchmark coverage by
   sector) — the metric the founder shows investors and acquirers.

**Gate (M16)**: After seeding fixtures (Wirecard + ≥4 public mid-caps), the Wirecard
adjustment log renders benchmark chips with honest n; a deal in an unseeded sector
shows "insufficient corpus"; no company name from an `engagement` record is
retrievable through any benchmark endpoint (test asserts anonymisation).

---

### AGENTS_26 — IC-Grade Distribution: Watermarks, Share Links, Living Excel (M16)

Partner rationale: The PRD is right that a PDF travels — but deal PDFs travel to
lenders, co-investors, and LPs, and *that* is where my confidentiality exposure
lives. Also right that Excel builds trust — but a dead-values Excel is a one-way
gift; an Excel with **live formulas** whose assumptions I can bend inside my own
model is a tool I open every day of the deal. This package makes Fany's outputs
behave like documents from a firm that understands how deal documents actually move.

**Scope**:
1. Watermarking (`output` service): every generated PDF carries a diagonal watermark
   (recipient name/email + timestamp + deal code) and a footer disclosure line.
   Generated per-recipient at share time, not baked into the master.
2. Expiring share links:
   ```
   POST /deals/{deal_id}/shares    # {artifact, recipient_email, expires_in_days, watermark: true}
   GET  /shares/{token}            # serves watermarked artifact; logs access
   DELETE /deals/{deal_id}/shares/{id}   # revoke
   ```
   Access events (who, when, IP) in the audit trail and visible on the deal
   workspace — "the lender opened the pack 14 times" is negotiation intelligence I
   will pay for by itself.
3. Living Excel: DCF/LBO export rebuilt with formula cells (openpyxl formulas — no
   new dependency): assumptions sheet → model sheets reference it; changing WACC in
   cell B4 recomputes the sheet in my Excel, offline. Adjustment log as a filterable
   table sheet with source-ref column (AGENTS_20 footnotes).
4. Language variants (`output`): analysis pack and one-pager renderable in French
   (v1), Dutch/German (config-ready, post-MVP) — the beachhead is France/Benelux and
   IC packs at French funds are written in French. Template-level i18n only; the
   underlying numbers and audit trail stay canonical.
5. Branding integration: watermarks and share pages respect AGENTS_19 white-label
   config.

**Gate (M16)**: Share a Wirecard one-pager to a test recipient → link serves a PDF
watermarked with their email; access logged and visible in the workspace; link dies
after expiry and after revocation; exported LBO opens in LibreOffice, changing the
entry multiple cell recomputes IRR with no macros; one-pager renders in French from
the same run data.

---

## 4. Explicitly Not Doing (and why)

| Rejected | Reason |
| :-- | :-- |
| Real-time multi-analyst collaboration (ENH P6) | Deal teams are 2–3 people; the flag tracker (AGENTS_22) covers coordination. WebSocket CRDT infrastructure for a 3-person team is résumé-driven development. |
| Mobile app | Partners review packs on iPads → the PDF already works. Responsive portal polish (ENH P7) is enough; a native app is a year-3 vanity project. |
| Custom rule-authoring UI (ENH P9) | Practitioners give feedback through the AGENTS_22 resolution flow; founders encode rules. A rules IDE for customers dilutes methodology standardisation — which PRD Moat 3 says to defend. |
| In-portal spreadsheet editor | The living Excel (AGENTS_26) meets analysts where they live. Rebuilding Excel in the browser is a graveyard with excellent headstones. |
| More LLM providers / model zoo | The multi-LLM config exists. Model churn is invisible to the buyer; evidence quality is not. |

## 5. Extended Milestones

| Milestone | Agents | Gate |
| :-- | :-- | :-- |
| **M12.9 — Trust fixes** | §2 (P0/P1 fixes) | Two-org/two-team/one-restart E2E: isolation holds, Excel opens, credits decrement, unauth bounced |
| **M13 — Evidence** | 20 | Any number → highlighted source page < 1s; PDF footnote refs |
| **M14 — Diligence workflow** | 21, 22 | Cited Q&A on Wirecard; flag lifecycle → feedback loop; meeting pack PDF |
| **M15 — Living deal & funnel** | 23, 24 | Incremental re-run + delta memo; progress SSE + preliminary flags; screening 2-pager + upgrade carry-over |
| **M16 — Moat & distribution** | 25, 26 | Benchmark chips with honest n; watermarked expiring share links + access log; formula-live Excel; French one-pager |

Dependency notes: AGENTS_20 blocks 21/22/25/26 (they all cite evidence). AGENTS_23
blocks 24 (upgrade = incremental run). Everything in §2 blocks everything.

```
§2 fixes ──> AGENTS_20 ──┬──> AGENTS_21
                         ├──> AGENTS_22
                         ├──> AGENTS_25
                         └──> AGENTS_26
             AGENTS_23 ──────> AGENTS_24
```
(AGENTS_23 depends only on §2; runs parallel to AGENTS_20.)

## 6. The One-Sentence Test

Every package above passes the same test, stated once: *does this help a VP defend a
number, kill a bad deal faster, or look sharper in a room?* Evidence drill-down
(defend), screening + delta memo (kill faster), meeting pack + benchmarks (look
sharper). Features that passed none of the three are in §4.
