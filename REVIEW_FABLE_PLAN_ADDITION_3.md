# REVIEW — What Comes After the PE Partner Cut (Fable review, PLAN_ADDITION_3 candidate)

> Scope: forward-looking. `REVIEW_FABLE_PLAN_ADDITION_2.md`'s punch list is
> fully ✅ (only the live Stripe SKU object and the assembled-17-service browser
> E2E remain, both infra-bound). This document is not a verification pass — it
> is the answer to "what should be enhanced or added next", written with the
> two hats the PRD says decide this company's fate: **the CFO's** (revenue
> architecture, unit economics, retention mechanics) and **the founder's**
> (moat monetization, exit multiple, sales motion). Every claim about what
> exists was checked against the working tree at `6539127`.

---

## 1. Verdict

**You have finished building the demo. You have not finished building the
business.** ADDITION_2 delivered the Tuesday-8am-IC-room product: evidence
click-through, cited Q&A, flag workflow, delta memos, screening funnel,
benchmark chips, watermarked share links, living Excel. Those close the *sale*.
What is thin is everything that closes the *second year*: recurring revenue,
per-deal margin visibility, renewal instrumentation, and the compliance
paperwork that turns "auditable by design" from a slide into a checkbox a CISO
can tick.

The single most important finding in this review:

> **The recurring-revenue product the PRD's entire financial model rests on —
> portfolio monitoring at EUR 800/company/month — is a `503` stub
> (`services/dashboard/src/fany_dashboard/api/app.py:130`), while its engine
> was already built and shipped under a different name.** The AGENTS_23
> machinery (append-only `AnalysisVersion` log, `diff_analyses`, delta memo
> PDF, incremental re-run with automatic changed-document detection) *is*
> portfolio monitoring. A quarterly upload of a portfolio company's statements
> is just a drip-fed data room. The distance from "deal tool" to "ARR product"
> is a scheduler, a billing product, and one portal page.

Why this dominates everything else on financial grounds: per-deal engagement
revenue (EUR 4.5–38K) is lumpy, project-shaped, and valued by acquirers at
~1–2× revenue. Monitoring revenue is contracted, monthly, and valued at 5–10×.
The PRD's own exit thesis (Datasite/Kroll/LSEG at EUR 15–40M) prices on ARR
and dataset size — and a fund with 12 portfolio companies on monitoring is
EUR 115K/year of ARR *per client* that also feeds the benchmark corpus
quarterly instead of only at deal events. Same engine, better revenue quality,
faster moat accretion. Build this before any new analysis feature.

The rest of the review is ranked by the same test §6 states: **does this raise
ARR, protect gross margin, or increase the exit multiple?** Features that only
make the analysis marginally better are explicitly deferred (§5).

---

## 2. Where the business layer stands today (checked, not assumed)

| Capability | State | Evidence |
| :-- | :-- | :-- |
| Per-deal + screening billing | ✅ real | 0.1-credit debit, upgrade credit note, `SCREENING_PRICE_CENTS` (`fany_config/screening.py:24`), durable debit idempotency |
| Retainer / deal credits | ✅ shape exists | `deals_used: float`, monthly/overage pricing on `subscription.py`; no credit-expiry nudges, no rollover mechanics surfaced |
| Invoice history | ✅ Stripe-mirror only | `invoice_service.py` records Stripe invoices; no engagement-letter / PO-number / payment-terms motion for five-figure B2B invoices |
| Portfolio monitoring | ❌ 503 stub | `dashboard/api/app.py:130–162`; schema scaffolded in `infra/init/portfolio_schema.sql`; feature flags already on `subscription.py:27` and `organization.py:74` |
| LLM cost tracking | ⚠️ per-category only | `fany_llm/cost.py` + `fany_obs` rate-card tracker; `record()` takes no `deal_id`/`run_id` — **gross margin per deal is unmeasurable** |
| Sales metrics | ✅ shipped | screened→full conversion + corpus growth on the admin panel (ADDITION_2 #11) |
| Fine-tune training pipeline | ✅ seam exists | `fany_rules/training.py` exports deduped `(rule, version, deal)` examples — the month-18 Unsloth prerequisite the PRD demanded from day one is real |
| Client-facing rules versioning | ⚠️ internal only | rule versions increment on feedback, but no portal changelog ("you are on rules v1.4, updated from 23 validations" — PRD Moat 2's trust mechanic) |
| GDPR / offboarding | ⚠️ piecewise | per-document erasure (`ingestion/registry.py:259`), user deactivation, 7-year audit retention — but **no deal-level offboarding flow**, and the benchmark-survives-deletion carve-out is nowhere written down |
| EU AI Act positioning | ⚠️ substrate only | audit envelopes, confidence, versioned rules all exist; nothing assembles them into a per-deal disclosure artifact a compliance officer can file |
| Q&A not-found → coverage map | ❌ still open | carried over from ADDITION_2 review (§AGENTS_21 gaps); never made the punch list |

---

## 3. Proposed work packages (AGENTS_27–31, M17–M19)

### AGENTS_27 — Portfolio Monitoring: the ARR product (M17)

**The highest-ROI item in this document, and mostly assembly.**

Founder rationale: one anchor client's deal flow is 8–15 deals/year; their
portfolio is 10–20 companies *held for 4–7 years*. Monitoring converts a
transactional relationship into a subscription, makes churn structurally
painful (Fany-normalised financials become the portfolio baseline — PRD Moat 3
verbatim), and compounds the benchmark corpus quarterly. It is also the
natural wedge into the CFO office of the portfolio company itself (year-3
optionality, not scoped here).

Scope:
1. `portfolio_company` record (org-scoped) + recurring snapshot run: each
   quarter's statements upload triggers an incremental run against the prior
   snapshot version — literally `detect_changed_documents: true` on the
   existing AGENTS_23 path. The delta memo *is* the quarterly deliverable:
   "Adjusted EBITDA moved EUR X; two new flags; covenant headroom tightened."
2. Baseline continuity: the acquisition deal's final full analysis version
   seeds snapshot v0 (the deal→portfolio handoff is one FK, and it is the
   lock-in moment — the fund's monitoring baseline is now Fany-normalised).
3. Billing: `portfolio_monitoring` product, EUR 800/company/month, prorated
   per company-month; wire the already-existing boolean flags to something.
4. Drift flags: reuse the specialist flag machinery on the delta — covenant
   proximity, working-capital drift, one-off recurrence ("the 'one-off'
   restructuring cost has now appeared three quarters running" — the flag a
   board member pays for).
5. Portal: portfolio tab — companies × quarters grid, sparkline of adjusted
   EBITDA, open drift flags; delta memo download per quarter.

Gate (M17): a fixture company with v0 baseline + two quarterly uploads renders
a portfolio grid with an EBITDA sparkline, produces two delta memos, bills 2 ×
EUR 800 per company-month idempotently, and a recurring "one-off" raises a
drift flag on the second quarter.

### AGENTS_28 — Unit Economics: know your margin per deal (M17)

CFO rationale: the screening tier is priced at EUR 750 and the plan's own
economics argument ("volume over margin") only works if screening COGS is
actually ~EUR 20–60 of LLM spend. Today nobody can verify that: the cost
tracker aggregates by category, not by run. A pricing mistake here is silent
and compounding — and "gross margin per deal: 94%" is the single number that
moves a seed valuation conversation.

Scope:
1. Thread `run_id`/`deal_id`/`org_id` through `fany_llm.cost.record_call`
   (the context dict already reaches every specialist — same seam ADDITION_2
   used for `llm_category`); persist per-run cost rows.
2. Admin metrics gains: cost per run, mean cost per screening vs full deal,
   gross margin per product line (price constants already exist), monthly LLM
   spend by org. Extend the existing `/bff/admin/metrics` fan-out.
3. Margin guard: an alert (existing notifications vocabulary) when a single
   run's LLM spend exceeds a configurable fraction of its product price —
   catches both runaway prompts and underpriced deal scopes.
4. Price scoping: the PRD sells EUR 4.5–38K *scoped by target size, doc
   volume, depth*. Add a deterministic quote function (revenue band × doc
   count × depth → price) exposed on the admin panel — a sales tool, one pure
   function, no Stripe dependency.

Gate (M17): a screening run on the 6-doc fixture records per-run cost rows;
admin metrics shows cost-per-screening and margin vs EUR 750; an artificially
low margin threshold fires the alert; the quote function is covered by a table
test over the PRD's published band.

### AGENTS_29 — Renewal Instrumentation: make retention measurable (M18)

CFO rationale: year-two revenue is retainer migration, and retainers renew on
demonstrated usage, not sentiment. The raw events all exist (runs, Q&A,
share-link opens, flag resolutions); nothing aggregates them into either the
internal NRR view or the customer-facing "here is what you got" view. Renewal
decks that write themselves are the cheapest revenue this company will ever
earn.

Scope:
1. Org usage rollup: deals run (screen/full), Q&A volume, packs shared +
   opened-by-counterparty counts, credits consumed vs contracted, QoQ — one
   endpoint, one admin page.
2. Credit hygiene: expiry nudges ("3 deal credits expire this quarter") via
   the notifications service; unused-credit visibility on the client's own
   billing page. Counterintuitive but correct: funds renew retainers they
   *used*; hiding breakage optimizes one quarter and loses year three.
3. Client-facing rules changelog: "rules engine v1.4 — updated from 23
   practitioner validations, 4 from your fund" on the portal (data exists in
   the feedback records; PRD Moat 2 says transparency is what makes the
   feedback loop feel collaborative rather than extractive).
4. Vendor recall: on deal creation, fingerprint-match the target against the
   org's *own* prior deals/screens ("you screened this company in 2025-03 —
   view the prior 2-pager"). Strictly org-scoped — cross-org recall would be
   a confidentiality breach, and the isolation tests should say so.

Gate (M18): a two-org fixture shows correct per-org rollups with no leakage;
a credit expiring inside the window emits exactly one nudge; the changelog
renders the fund's own contribution count; re-screening a fingerprint-matched
target surfaces the prior analysis for the same org and never across orgs.

### AGENTS_30 — Compliance Productization: sell the moat you already built (M18)

Founder rationale: Moat 4 (EU AI Act positioning) is the only moat that is
*cheap now and prohibitive later*, and the substrate — audit envelopes,
confidence levels, versioned rules, honest model strings (ADDITION_2 made
these true) — is complete. What is missing is the ~20% that makes it sellable:
artifacts a compliance officer can file without asking questions.

Scope:
1. Per-deal **AI disclosure annex** PDF (`output` service, same layout
   family): models used per category (the audit trail now records what
   actually ran), rules engine version, confidence methodology, human-review
   points (flag lifecycle), data-handling statement. Auto-appended to the
   analysis pack on request. This is Article 13 as a deliverable, not a claim.
2. Vendor security pack: a static, versioned answers document for the CISO
   checklist (SSO/SAML, tenancy isolation, retention, subprocessors, DORA
   outsourcing questions) — generated from config where possible so it cannot
   drift from reality (e.g. the retention figure comes from
   `AUDIT_RETENTION_YEARS`, not a Word doc).
3. Deal offboarding: `DELETE`-grade flow that purges raw documents and
   renders (ingestion erasure already exists per-document), **retains** the
   7-year audit trail, and **retains anonymised benchmark observations** —
   the carve-out that protects the primary moat must be mechanical and
   documented, because the first enterprise DPA negotiation will ask exactly
   this question and "we keep sector/size-band aggregates with no company
   identifiers" is a winnable answer only if the code provably does that.
4. Q&A not-found → coverage map (the carried-over ADDITION_2 gap): a
   not-found answer appends a `requested-not-received` candidate to the deal's
   coverage map — closing the loop the plan originally specified.

Gate (M18): the Wirecard fixture produces a disclosure annex naming the real
models and rule versions from its own audit trail; deal offboarding deletes
document blobs, leaves the audit trail and benchmark rows intact, and the
existing anonymisation test still passes; a not-found Q&A appears on the
coverage map.

### AGENTS_31 — Coverage Map → Document Request List (M19, small)

Partner rationale: the coverage map already knows what is missing; the analyst
still hand-writes the request email to the seller's advisor. Generate it: a
ranked document request list (what, why it matters, which analysis it blocks),
en/fr, as PDF + copyable text. Track `requested_at`/`received` so the next
drip run updates it. Tiny package, daily-touch feature — and daily use is what
makes renewals trivial (the AGENTS_21 lesson, reapplied).

Gate (M19): from a partial fixture, the request list names the missing
statements with the analysis each blocks, renders in French, and marking one
received flips it on the next incremental run.

---

## 4. Sequencing and effort

| Milestone | Packages | Revenue lens |
| :-- | :-- | :-- |
| **M17** | 27 (portfolio ARR) + 28 (unit economics) | Creates the recurring line; makes margin visible before volume scales |
| **M18** | 29 (renewal) + 30 (compliance pack) | Protects year-two revenue; arms enterprise sales |
| **M19** | 31 (request list) + carried-over infra debts | Daily-use stickiness; demo credibility |

Dependency notes: 27 reuses AGENTS_23 wholesale and blocks nothing. 28's cost
seam should land *before* 27 scales (monitoring runs are exactly the volume
that makes untracked spend expensive). 29.3 depends only on existing feedback
records. 30 is parallel to everything.

Carried-over debts that gate commercial claims, unchanged from ADDITION_2:
the live Stripe SKU object, the assembled-17-service browser E2E (both still
infra-bound), and the BFF's sync-httpx-in-async-route ceiling (tracked; becomes
urgent the day portfolio monitoring multiplies request volume).

---

## 5. Explicitly not yet (and why)

| Deferred | Reason |
| :-- | :-- |
| Sell-side / VDD product | Same engine, different buyer, different sales motion. Real (doubles TAM) but a year-2 bet that would fork positioning before the beachhead has a reference customer. Revisit after 2 paying funds. |
| Benchmark intelligence as a sellable report ("State of French mid-market adjustments") | The corpus endpoints exist, but publishing at n<50 engagement deals invites the numerate buyer to call the moat thin. The corpus-growth admin stat tells you when: gate on n, not on calendar. |
| Data-room API integrations (Datasite/Intralinks) | PRD Session 5 already ruled: year-2. Manual upload is not what loses deals at this stage. |
| Unsloth fine-tune | Month-18 per the PRD. The prerequisite (training-data export with dedup) already exists in `fany_rules/training.py` — keep logging, don't train. |
| Portfolio-company CFO portal | The year-3 wedge AGENTS_27 creates. Naming it here so nobody builds it early. |
| In-portal sensitivity simulator | The living Excel already lets the analyst bend assumptions in their own model; a web recompute duplicates that for demo sparkle. Rejected on the same grounds ADDITION_2 §4 rejected the spreadsheet editor. |

---

## 6. The One-Sentence Test, financial edition

ADDITION_2's test was *"does this help a VP defend a number, kill a bad deal
faster, or look sharper in a room?"* — a product test, and the product passed
it. The next tranche answers to a different examiner: **does this raise ARR
(27, 31), protect gross margin (28), reduce churn (29), or increase what an
acquirer pays per euro of revenue (27, 30)?** Every package above names its
line on the income statement. Features that could not are in §5.

The uncomfortable summary a board member would give: *the engineering is ahead
of the business. The delta engine you built for drip-fed data rooms is a
subscription product nobody has switched on; the LLM bill is untagged; and the
compliance story that excludes your US competitors is still a property of the
codebase rather than a PDF in a sales folder. None of this is research — it is
assembly of parts you already shipped, which is exactly what makes it the
cheapest revenue on the roadmap.*
