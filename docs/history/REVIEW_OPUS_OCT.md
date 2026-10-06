# REVIEW — Opus, October 2026

> Scope: business purpose (PRD.md) checked against the working tree at
> `6978b20` (branch `feat/plan-addition-3-agents-27-31`). Each claim below was
> reproduced with a command or a file:line reference. Earlier reviews
> (FULL_REVIEW_1–7, FABLE ×3) dealt mostly with the platform (auth, tenancy,
> billing, persistence), and those areas are now in decent shape. This review
> asks a different question: **does the product produce the one number it
> exists to produce, correctly, from a real data room?**

---

## 1. Verdict

**No. Fixing that matters more than anything else on the roadmap.**

The PRD defines the product in one sentence: *"principled, auditable
normalisation of reported financials into adjusted financials"*, delivered as
the Reported EBITDA → Adjusted EBITDA bridge, which the PRD calls *"the single
most important visual in the entire output."* Today:

1. **Reported EBITDA is computed wrong.** It adds up every operating-profit line
   across every document and every year in the deal.
2. **Adjusted EBITDA ignores the adjustments.** The bridge does not reconcile.
3. **The table parser misreads real financial statements.** It picks up note
   numbers, drops German-format numbers and bracketed negatives, and ignores
   scale.
4. **59% of the rule pack (45 of 76 rules) can never fire**, and that includes
   the core EBITDA add-backs.
5. **Every specialist LLM "judgment" call is paid for and then thrown away.**
6. **The Wirecard demo has never seen a Wirecard PDF.** It runs on hand-built
   JSON shaped to trigger the four flags, and a golden snapshot locks in the
   wrong numbers from item 1.

Meanwhile the repo has 17 services, about 57K lines of Python, 33 compose
services, OAuth/SAML/MFA, branding, teams, webhooks, Stripe, portfolio billing
and 43 planning documents at the root. The PRD's governing principle was
*"Build only what creates proprietary value… every hour spent building
commodity infrastructure is an hour not spent building your moat."* The
codebase has inverted that rule. The platform is enterprise-grade, and the
engine underneath it is a demo.

The first VP who uploads a real data room will see a wrong reported EBITDA on
page 1 of the deal signal. In FDD that ends the relationship. A wrong
number is worse than no number, which is the PRD's own argument against
building the DCF too early.

**Recommendation: freeze platform work and spend the next milestone only on
engine correctness against real filings.** The six items in §2 are concrete and
mostly small.

---

## 2. Critical findings (the engine)

### C1. Reported EBITDA sums all years and all profit lines

`services/agents/src/fany_agents/router/graph.py:361` and `:490` (also
`services/output/src/fany_output/pack_service.py:443`):

```python
ebitda=_sum_canonical(reported_items,
    {"OperatingProfitEBIT", "OperatingProfitOrLoss", "EarningsBeforeInterestAndTax", "EBITDA"})
```

- `_sum_canonical` (`graph.py:602`) adds up **every** matching line item in
  the graph slice: every document and every fiscal year.
- If a statement shows both EBIT and EBITDA, the two are added together.
- EBIT is treated as EBITDA, and D&A is never added back.
- Revenue has the same problem.

**Evidence: the golden snapshot freezes this bug.**
`tests/e2e/golden/adjusted_financials.json`:

| field | value | what it actually is |
| :-- | :-- | :-- |
| `reported.ebitda` | 770.3 | 30.0 (2016) + 320.3 (2017) + 420.0 (2018) operating profit |
| `reported.revenue` | 5050.3 | 1300 + 1750.3 + 2000, i.e. three years added together |

**Fix:** line items need a `period` (fiscal year). EBITDA should be computed
per period as `EBIT + D&A`, or taken from an explicit EBITDA line when one
exists, and never by summing both. The deal signal should show the latest
full year (or LTM). Regenerate the golden file *after* fixing this, and add one
assertion that reported EBITDA for 2018 equals the 2018 figure.

### C2. Adjusted EBITDA does not reflect the adjustments, so the bridge doesn't close

`_apply_deltas` (`graph.py:614`) applies each delta to *its own* line item, for
example the revenue line or a restructuring-expense line. Adjusted EBITDA is
then re-summed over the operating-profit canonicals only, so any adjustment
that targets a non-EBIT line has no effect. In the golden file there is one
adjustment of **−400**, and `adjusted.ebitda` is still **770.3**. The waterfall
reads *770.3 → −400 → 770.3*.

**Fix:** `adjusted_ebitda = reported_ebitda + Σ(delta of adjustments in EBITDA scope)`.
Make the bridge the source of truth, and add an invariant test:
`bridge.steps[-1].running == reported + sum(deltas)`. That one test would
have caught C1 and C2.

### C3. The statement parser misreads real statements

`services/graph/src/fany_graph/extraction/statement.py`. I reproduced the
results below with `uv run python -c "from fany_graph.extraction.statement import …"`:

| Input row (typical annual report) | Parsed | Correct |
| :-- | :-- | :-- |
| `Revenue \| 5 \| 2,016,190 \| 1,489,955` (Note column) | **5.0** | 2,016,190 (FY), 1,489,955 (PY) |
| `Umsatzerlöse \| 2.016.190 \| 1.489.955` (German) | **None** | 2,016,190 |
| `Revenue \| 1.234` (DE/FR thousands) | **1.234** | 1,234 |
| `Net income \| (1,234)` | **None** | −1,234 |
| `Sales \| €m 1,234.5` | **None** | 1,234.5 m |

On top of the cases above:
- `currency="EUR"` is hard-coded (`:130`).
- The unit (TEUR / €m / k€) is never read.
- A table without a caption defaults to `"pl"` (`:52`), so balance-sheet items
  get labelled as P&L.
- Comparative columns are thrown away. The previous year is reconstructed
  instead from *the previous annual report document*
  (`linker/enrichment.py:260`), so with a single annual report (the normal
  data-room case) every growth, DSO-trend and divergence check silently does
  nothing.

The beachhead is France and Benelux and the demo is German. Locale-aware
number parsing is the core of this product, not an edge case.

**Fix (in order):**
1. Detect the header row and map columns to periods. Skip "Note" or "Notes"
   columns.
2. Pick the locale from the jurisdiction and the cell itself: if the separator
   is followed by exactly three digits, treat it as a thousands separator.
3. Read bracketed values as negative, and treat `–` or `-` as zero.
4. Detect the scale from the caption or header and store values in units.
5. Emit one line item per (label, period).

Use 20 real statement pages (Wirecard 2017 consolidated, two French mid-caps,
one Dutch, one Belgian) as a table-driven test with hand-checked expected
values. This is the moat the PRD describes ("IFRS normalisation… months of
work and significant IP"). It is currently 175 lines.

### C4. 45 of 76 CFI rules can never fire

Each rule's first condition is `line_item.matches_canonical`. I compared those
canonicals with every name the IFRS normaliser can emit (taxonomy plus
`mappings.csv` plus `mappings.json`, 91 names in total):

- **45/76 rules reference only canonicals the normaliser cannot emit.** Among
  them: `cfi.expense.add_back.restructuring`, `.impairment`, `.r_and_d`,
  `.disposal_loss`, `.fair_value_movement`, `cfi.balance_sheet.pension_deficit`,
  `.off_balance_exposure`, `.capitalised_interest`, `cfi.management_cfo_change`.
  These are the add-backs that turn EBITDA into adjusted EBITDA.
- Of the 116 distinct canonicals the rules reference, only 9 appear in the
  mappings.
- The specialists also match on names the normaliser never emits:
  `RightOfUseAsset` (the taxonomy has `RightOfUseAssets`), `LeaseLiability`,
  `AccountsReceivable`, `RevenueFromContracts`, `DeferredRevenue`,
  `ResearchAndDevelopment`, `OperatingExpense`.
- The LLM fallback (`ifrs/normaliser.py:296`) only offers the model the
  **first 40** canonical names.

The README's claim that the "CFI base pack now has 76 rules (exceeds PRD
target)" counts rules that exist, not rules that work.

**Fix:** add one test that loads the pack and asserts every canonical any rule
or specialist references is in the normaliser's emittable set. It will fail
now. Then either extend the taxonomy and mappings or rewrite the rules.
Validate at `load_pack` time so this cannot regress. Pass the full taxonomy to
the LLM; at about 91 names it fits easily.

### C5. Specialist LLM judgments are paid for and thrown away

All 10 `self.judge(...)` call sites in `services/agents/src/fany_agents/specialists/*.py`
discard the return value (`grep -rn "= self.judge" services/agents` returns
nothing). The prompts ask for `RISK=<low|medium|high>;RATIONALE=…`, and nothing
parses the reply. Each run pays for `judgment` and `critical_flag` (GLM-tier)
calls that cannot change any adjustment, flag, confidence or rationale. The
"crown jewel" (PRD Layer 3) is a deterministic threshold engine with an LLM
bill attached. AGENTS_28 now measures that bill per run, which means it is
measuring pure waste.

**Fix, pick one:**
- **Cheaper:** remove the calls and call Layer 3 what it is (deterministic,
  explainable). That is an honest position under the EU AI Act.
- **Better:** parse the verdict, let it set flag severity and confidence (and
  for `critical_flag`, let it veto or confirm), and put the rationale in the
  red-flags report with the prompt and response hash already recorded.

Keeping the calls without using them is the only wrong option.

### C6. The Wirecard demo is circular

`data/datasets/wirecard/manifest.json`: *"Synthetic, red-flag-bearing
representation… (synthetic Docling payload)… Figures are in millions of EUR,
rounded."* The M9 gate passes because the inputs were written so that it
passes. They bypass Docling and the table parser (C3) entirely and use a
keyword-matching stand-in for the LLM (`tests/e2e/conftest.py:58`). The README
and pitch say *"Fany runs the full stack on the public filings."* That
statement is not true today, and one partner who asks "can I see it on the
actual PDF?" would expose it.

The secondary and tertiary PRD datasets (`data/datasets/sec`, `esma`, `cfi`)
are **empty**. The "parse 500 SEC comment letters" rules source has not been
started.

**Fix:** add `make demo-real`, which downloads the Wirecard 2017 and 2018
annual report PDFs, runs Docling, then extraction, rules, specialists and
output, and reports which of the four flags fire. Keep the synthetic gate as
a unit-level regression test, but **rename it** so nobody confuses the two.
The real-PDF result is the new M9 gate.

---

## 3. High findings (business model ↔ code)

### H1. Portfolio monitoring ("the ARR product") runs on typed-in numbers

`portal/api/app.py:101-120,1208`: a snapshot is either a full
`AdjustedFinancials` payload or a manual `{period, ebitda, revenue}` that the
portal form submits. No quarterly upload starts an engine run, and nothing
schedules one. The sparkline, delta memo and EUR 800/company/month bill are
therefore built on numbers the customer typed in themselves. That is a
spreadsheet. The PRD's Moat 3 depends on *Fany-normalised* baselines.

**Fix:** a quarterly upload should create an incremental deal run (the
AGENTS_23 path) and record its `AdjustedFinancials` as the snapshot. Remove the
manual EBITDA form, or label it clearly as "unverified, manual". **Do not
bill EUR 800/month until C1–C3 are fixed.** Otherwise you are charging monthly
for a wrong number.

### H2. Platform scope is far beyond what a pre-revenue solo founder needs

| Area | Lines (src) | Needed before 2 paying customers? |
| :-- | --: | :-- |
| agents + rules + graph + models (the moat) | ~16.4K | **yes, and under-invested** |
| auth (JWT, Google, SAML, MFA, backup codes) | 4.9K | Email login only. SAML is a year-2 procurement request |
| integrations (OAuth providers, webhooks) | 4.4K | No |
| billing (Stripe, credit notes, proration, expiry nudges) | 3.7K | Invoices for 1–2 anchor clients can be manual |
| branding | 2.8K | No (PRD Moat 3 says *resist* customisation) |
| admin + teams + settings + notifications | 7.0K | A minimal admin, at most |
| portal BFF (`app.py` 2,411 + `clients.py` 1,899) | 4.7K | Yes, but it is a fan-out over 16 HTTP services |

The cost is real. 17 Dockerfiles and 33 compose services for a product whose
year-one deliverable is *"a PDF by Monday morning."* Every cross-service
contract (see the commit message of `6978b20`: 51-char kind in VARCHAR(32),
missing alembic columns, "every insert failed silently") is a bug class that a
modular monolith doesn't have. Most of the fixes in the last three review
cycles were for bugs at service seams, not in the engine.

**Recommendation:**
- **Do not build any new platform features.**
- Merge the services into **one FastAPI app with in-process modules**: ingestion,
  graph, rules, agents, models, audit and output are already plain Python
  packages behind protocols. Keep `docker compose` with app, postgres,
  falkordb, minio and redis.
- Put branding, integrations, teams and SAML behind a `deferred/` directory
  (don't delete; they're done). Take them off the deploy path.
- This deletes most of the HTTP clients (`portal/clients.py`, `dashboard/clients.py`)
  and the per-upstream degradation logic.
- This is about a week of work, and it removes the failure mode the last
  three reviews kept hitting.

### H3. The feedback-loop moat has no real signal yet, and nothing tests that it is captured

Moat 2 (practitioner feedback leading to a new rules version) and Moat 1 (the
adjustment dataset leading to an Unsloth fine-tune) both depend on adjustments
being *right enough to argue with*. With C1–C4 in place, an analyst would
reject nearly everything for mechanical reasons ("that's the note number").
That poisons the training data the PRD says to log *"with that intention from
day one."* `fany_rules/training.py` exports `(rule, version, deal)` examples
regardless of whether the input extraction was sane.

**Fix:**
- Add a `rejection_reason` enum with `extraction_error` distinct from
  `judgment_disagreement`.
- Exclude `extraction_error` rows from training export and from rule-version
  staging. Otherwise feedback on parser bugs will retune the rules.

### H4. The deal signal shows a valuation range on top of a wrong EBITDA

The PRD's sequencing principle: *"do not build the DCF before the adjusted
financials engine works cleanly. A DCF on unadjusted numbers… gives false
precision on a false foundation."* DCF and LBO (1,055 lines, Damodaran
loader, monthly refresh cron, IRR calibration tests) are wired into the
one-pager and fed from C1's summed EBITDA. Until C1–C3 pass on real filings,
gate the valuation block behind a flag that defaults to **off** on the deal
signal.

---

## 4. Medium findings

- **M1. "Empty allow-list means all deals" fails open.** `Principal.can_access_deal`
  (`portal/auth.py:46`): an empty `deal_ids` grants every deal for the client.
  Any code path that builds a Principal and forgets the list (dev mint, a
  future SSO path) widens access silently. Use `None` for "all deals" and treat
  an empty set as "no deals".
- **M2. SAML signature verification is skipped when `FANY_ENV=dev`**
  (`auth/services/saml_service.py:91`). One wrong env var on a staging box that
  holds real client data means unsigned assertions get accepted. Tie it to an
  explicit `FANY_SAML_INSECURE_SKIP_VERIFY=1`, or simply move SAML to
  `deferred/` (H2).
- **M3. Confidence numbers are not calibrated.** Specialist confidences are
  hand-picked constants (`0.85 if share >= 0.1 else 0.7`, `revenue.py:131`).
  The PRD sells "High / Medium / Requires Verification". Show those three
  labels and stop showing two-decimal pseudo-precision until a feedback corpus
  exists to calibrate against.
- **M4. Sign conventions are undefined.** Rules write `delta: negate(line_item.value)`
  for an expense add-back. Whether that raises or lowers EBITDA depends on how
  the extractor signed the expense, and C3 doesn't sign anything consistently.
  Pick one convention (expenses negative, add-backs positive to EBITDA),
  document it in `fany_config/adjusted_financials.py`, and assert it in the
  bridge invariant test (C2).
- **M5. Root documentation sprawl.** 43 markdown files and about 15K lines at
  the repo root (AGENTS_00–31, FULL_REVIEW_1–7, three FABLE reviews, PLAN plus
  three additions), plus four copies of agent rules (`.cursorrules`,
  `.windsurfrules`, `GEMINI.md`, `QODER.md`). Move the history to `docs/history/`
  and keep README, PRD, SETUP and AGENTS.md at the root. The README also makes
  claims that the code contradicts (76 rules, "full stack on the public
  filings"). Fix those claims when C4 and C6 land.

---

## 5. What is good (keep it)

- **The audit substrate is real.** Append-only versioned audit events,
  provenance on every node (`source_document_ulid`, page), rule
  `(id, version)` immutability, and prompt and response hashes. When the
  numbers become correct, the EU AI Act story holds up.
- **The rule DSL is a good shape.** YAML conditions over a frozen operator
  vocabulary are reviewable by a non-engineer FDD practitioner, which is what
  Moat 2 needs. The problem is vocabulary coverage (C4), not the design.
- **Specialists fail closed.** One specialist failing produces a `failed`
  result instead of crashing the run.
- **Platform hardening from earlier reviews held up.** Tenant isolation, the
  production secret guards (`portal/settings.py:103`,
  `auth/settings.py:134`), durable billing idempotency, the dev token mint
  disabled outside dev, and the BFF building payloads instead of trusting the
  browser.
- **Hermetic tests.** 1,114 tests, and the e2e suite runs without infra. It is
  pointed at synthetic inputs, but the harness itself is solid.

---

## 6. Proposed next milestone: "M-Real" (engine correctness on real filings)

Ordered. Each item has one gate. There is no new platform work and no new
service.

| # | Work | Gate |
| :-- | :-- | :-- |
| 1 | **Bridge invariant + period model** (C1, C2, M4): `period` on LineItem; EBITDA per period = EBIT + D&A; adjusted = reported + Σ in-scope deltas | Test: `adjusted == reported + Σdeltas` for every bridge; Wirecard FY2018 reported EBITDA equals the 2018 figure, not the 3-year sum |
| 2 | **Real statement parser** (C3): header/period columns, Note column skip, locale numbers, brackets, scale | Table test over 20 real statement pages (DE/FR/NL/BE), ≥ 98% of cells exact |
| 3 | **Rule reachability** (C4): emittable-canonical check in `load_pack`; extend taxonomy and mappings; full taxonomy in the LLM prompt | Test: 0 unreachable rules; restructuring and impairment add-backs fire on a real FR mid-cap |
| 4 | **LLM: use it or remove it** (C5) | Either 0 `judge` calls, or every call's verdict changes a field that a test asserts |
| 5 | **Real Wirecard run** (C6): `make demo-real` from the public PDFs | Report of which of the four PRD flags fire on real inputs, with page citations. Publish an honest result even if it is 2/4 |
| 6 | **Monitoring on the engine** (H1): quarterly upload creates an incremental run; manual form labelled "unverified"; no billing before #1–#3 | One portfolio company with two real quarterly filings produces two engine-derived snapshots |
| 7 | **Consolidate** (H2): one app process, `deferred/` for branding, integrations, teams and SAML | `docker compose up` brings up ≤ 6 containers and the full e2e still passes |

Items 1–4 are a few hundred lines in total. Item 2 is the real work, and it
is the IP the PRD says to own. Item 5 is what you show the INSEAD partner.
After it, the pitch *"the system surfaces the four red flags from the public
filings"* will either be true or have an honest number attached, and both
can be sold. The current state cannot.

---

## Appendix: reproduce the findings

```bash
# C1/C2: golden snapshot
uv run python -c "import json;d=json.load(open('tests/e2e/golden/adjusted_financials.json'));print(d['reported']['ebitda'],d['adjusted']['ebitda'],[a['delta_amount'] for a in d['adjustments']])"
# -> 770.3 770.3 [-400.0]

# C3: parser
uv run python -c "from fany_graph.extraction.statement import parse_line_item_pairs as p;print(p([['Revenue','5','2,016,190'],['Umsatzerlöse','2.016.190'],['Net income','(1,234)'],['Revenue','1.234']]))"
# -> [('Revenue', 5.0), ('Umsatzerlöse', None), ('Net income', None), ('Revenue', 1.234)]

# C5: discarded judgments
grep -rn "= self.judge" services/agents/src   # no output
```

---

## Implementation status (October 2026)

| Finding | Done | Evidence |
| :-- | :-- | :-- |
| C1 Reported EBITDA | Per-period EBITDA (explicit line, else EBIT + \|D&A\| from the same statement, CF D&A fallback), primary-statement selection, `period` on LineItem (schema 1.2.0) | `fany_config/financials.py`; `tests/agents/test_bridge_invariant.py`; synthetic FY2018 = 660m; real Wirecard 2017/2018 revenue + EBITDA match the published figures (`docs/demo/wirecard_real_result.md`) |
| C2 Bridge | adjusted = reported + Σ in-scope deltas (primary P&L lines above EBITDA, headline period); output walks exactly those | `test_bridge_invariant.py`, `test_wirecard_synthetic.py::test_bridge_closes` |
| C3 Parser | Header→period columns, Note columns (header + statistics), locale numbers, brackets/dashes/trailing minus, scale from caption/header/page line, side-by-side balance sheets, sign columns, document-level period fallback; Docling export keeps headers + captions | `tests/extraction/test_real_statement_pages.py`: 20 real pages (BE/NL/DE/FR/EN), 945/945 cells exact, 431/448 rows found |
| C4 Rule reachability | Taxonomy + 555 EN/DE/FR/NL/BE mappings; 75 rules rewritten; `load_pack` refuses dead rules; full vocabulary in the LLM prompt; fuzzy guards | `tests/rules/test_rule_reachability.py` (restructuring + impairment add-backs fire on a FR P&L) |
| C5 LLM verdicts | Every specialist call goes through `assess`: materiality ±1 band, confidence, rationale + hash in the report | `tests/agents/test_llm_verdicts.py` |
| C6 Real Wirecard | `make demo-real` on the public PDFs (OCR where needed); synthetic gate renamed | 4/4 headline figures, 1/4 PRD flags, silent three explained |
| H1 Monitoring | Engine-run snapshots (BFF reads the run); manual = unverified, unbilled | `tests/dashboard/test_monitoring_on_engine.py` |
| H2 Consolidation | One app process (`infra/app_main.py`), one image, compose = 6 containers; teams/integrations/branding in `deferred/`, SAML behind `FANY_ENABLE_SAML` | `tests/infra/test_consolidated_app.py`; live `docker compose up` healthy, `make smoke` green; a real PDF uploaded through the BFF runs end to end (worker Docling → FalkorDB → Postgres rules → specialists) and reproduces the filing's revenue and EBITDA |
| H3 Rejection reason | `extraction_error` vs `judgment_disagreement` end to end; extraction errors never stage or train | `tests/rules/test_rejection_reason.py`, migration 006 |
| H4 Valuation | Withheld from the deal signal unless `FANY_SIGNAL_VALUATION=1` | `tests/output/test_one_page.py` |
| M1–M5 | Fail-closed deal scopes; explicit SAML skip flag; confidence bands; sign convention; docs moved, claims fixed | `tests/dashboard/test_scope_fail_closed.py`, `tests/auth/test_sso_robustness.py` |

The first live end-to-end run (upload → figures on the deployed stack) found
that no deployed run had ever analysed a document; each of these is now fixed
and pinned by a test:

- the agents runner had no graph client or rules runner: every run analysed
  an empty slice, reported `completed` and billed a deal credit; a deal with
  nothing extracted now fails visibly and is not billed;
- Docling could not import in the image (opencv's X/GL libraries were
  missing), so every upload fell back to pypdf: no tables, no statements (the
  image build now imports Docling);
- the extraction job was enqueued under a name no worker registers, and
  enqueue errors were swallowed, so async uploads stayed `received` forever;
- FalkorDB rejects map properties, so no LineItem with `extra` could be
  written; its query also lost edge direction;
- Postgres stores: JSONB and TIMESTAMPTZ read as strings, rule status read
  from the payload instead of its column, pgvector parameters swapped, tier
  rows without a Stripe price unreadable, and every connection left "idle in
  transaction" (locks held, one error poisoned the store until restart);
- the engine read only the first 500 graph nodes of a deal; one annual report
  is 600+, so footnotes and disclosures were silently dropped;
- Docling's dataframe export fused a statement's first row (usually revenue)
  into the header; a one-off add-back fired on an impairment the filing
  places in D&A (already below EBITDA); "(EBIT)" suffixes hid known labels.

Also fixed along the way, surfaced by the real filings and the live stack:
specialist copies double-counting rule add-backs; one-off add-back of an
entire opex line; working-capital ratios reading cash-flow lines; the
ingestion `deals`/`documents` tables being shadowed by an admin stub
(migration 007); first upload to a new deal violating the FK; worker env
leaking a host `REDIS_URL`; Docling OCR config that silently fell back to
pypdf.
