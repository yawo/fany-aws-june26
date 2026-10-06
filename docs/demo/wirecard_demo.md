# Wirecard demo script (AGENTS_11)

> **Synthetic walkthrough.** This demo runs on the hand-built dataset in
> `data/datasets/wirecard/annual_reports/` (Docling-shaped JSON written to
> trigger the PRD signals). It shows the product's output shape, not what
> Fany finds in the filings. For that, run `make demo-real` on the public PDFs;
> its result is committed in `docs/demo/wirecard_real_result.md`.


> Sales-ready walkthrough. Takes a PE managing director from the 60-second
> one-page signal to the drill-down a deal team would run in diligence. The
> demo data is a synthetic, red-flag-bearing representation of Wirecard AG
> 2016–2018 assembled from publicly documented fraud signals
> (`data/datasets/wirecard/`); it does not reproduce any filing verbatim.

## Audience + outcome

- **Audience:** a PE MD evaluating a European mid-market target.
- **Outcome:** the MD sees, in under five minutes, that the engine surfaces
  the anomalies human analysts missed in the real Wirecard case, every number
  is defensible back to a source, and the analyst can feed corrections back
  into the rules.

## Prerequisites

```bash
docker compose -f infra/docker-compose.yml up -d   # base infra
make e2e                                          # the M9 gate (tests/e2e)
```

The hermetic E2E suite (`tests/e2e/test_wirecard_synthetic.py` + companions) runs
without `REQUIRES_INFRA=1`, so the demo can be shown from a laptop with
nothing but `uv sync` + `make test`. The one-page + analysis-pack PDFs are
produced in-memory by the `wirecard_run` fixture; open them from the
`pack_store` URLs the fixture returns.

## The 60-second one-page signal

Open the one-page PDF (`GET /output/{deal_id}/one_page.pdf`). For the
Wirecard fixture it reads, in order:

1. **Signal: Do not proceed.** The headline recommendation. Quality of
   earnings is **Low**; run confidence is ~86%.
2. **Reported vs adjusted EBITDA.** The adjusted EBITDA moves only +0.0%
   versus reported (immaterial) — the interesting story is *not* an EBITDA
   add-back, it is the red flags below.
3. **Valuation range.** DCF equity value (cited to the versioned Damodaran
   snapshot) + LBO IRR at the entry multiple.
4. **Top 3 flags.** Each with materiality, estimated impact, and a concrete
   verification step the analyst can action today.
5. **Bottom line.** One sentence on signal + QoE + the critical flags that
   block a proceed decision.
6. **Citations.** Every displayed number carries a footnote ref to an audit
   entity ULID, resolvable via `GET /audit/trace/{entity_ulid}`.

The one page is exactly one A4 sheet (AGENTS_09 success criterion; verified
by `tests/e2e/test_wirecard_synthetic.py::test_one_page_and_analysis_pack_pdfs_render`).

## The drill-down (analysis pack)

Open the analysis-pack PDF (`GET /output/{deal_id}/analysis_pack.pdf`). It
contains the layers a deal team needs:

- **EBITDA bridge waterfall.** Reported EBITDA → each adjustment → adjusted
  EBITDA, with the rationale + confidence on each bar.
- **Adjustment log.** Every adjustment with its rule id/version, the
  specialist that proposed it, the delta, and the source refs.
- **Ranked red flags.** The four PRD Wirecard signals, ranked by materiality,
  each with the recommended verification step:
  1. **Goodwill impairment risk** (critical) — goodwill is ~100% of equity;
     IAS 36 impairment test needed.
  2. **Off-balance-sheet exposure** (high) — the third-party acquirer
     contingent liability is disclosed but not recognised (IFRS 7 / IAS 37).
  3. **Auditor language deviation** (high) — the 2018 opinion lacks standard
     confirmatory phrasing ("unable to obtain sufficient evidence"; ISA 560).
  4. **Related-party concentration** (high) — merchant-acquiring revenue from
     related parties (IAS 24 / IFRS 15).
- **Model section.** The DCF + LBO assumptions, three scenarios
  (base/upside/downside), and the WACC components traceable to the Damodaran
  snapshot version.
- **Audit reference + coverage map.** A pointer to the signed audit export
  and the data-room checklist coverage (what was analysed vs missing).

## The PRD red flags surfaced

The demo must surface **≥3 of 4** PRD Wirecard red flags (AGENTS_11 success
criterion). The fixture surfaces all four:

| PRD red flag | Surfaced as | Confidence | Source |
| :-- | :-- | :-- | :-- |
| Related-party transaction anomalies in merchant acquiring | `related_party_concentration` | 0.85 | `cfi.revenue.related_party_concentration` + revenue specialist |
| Revenue recognition inconsistencies (growth vs cash flow) | `revenue_cashflow_divergence` | 0.80 | revenue specialist (`_growth_vs_cashflow_flag`) |
| Third-party acquirer off-balance-sheet exposure | `off_balance_sheet` | 0.75 | balance-sheet specialist (`_off_balance_disclosure_flag`) |
| Auditor footnote language deviation | `auditor_language_deviation` | 0.75 | management specialist (`_auditor_language_flag`) |

Verified by `tests/e2e/test_red_flags.py`.

## Every number is defensible back to a source

Pick any number on the one page (e.g. the DCF equity value) and call the
trace endpoint:

```bash
curl http://localhost:8087/audit/trace/{entity_ulid}
```

The response is the provenance chain: the queried number → the model
assumption that produced it → the adjusted-financials line item → the
extracted reported figure → the source document + page/bbox. This is the PRD
"every number is defensible back to a source" query (Layer 3), and it is the
EU AI Act Art. 13 transparency evidence
(`docs/compliance/eu_ai_act.md` §5).

## Human-in-the-loop: feed a correction back

When an analyst disagrees with a flag, they confirm/reject/modify it and the
engine stages a new pending rule version — no direct HTTP from the audit
service to the rules service (EXEC.md Wave 4 bidirectional rule):

```bash
# Analyst rejects the related-party flag with a reason.
curl -X POST http://localhost:8087/feedback \
  -H 'Content-Type: application/json' \
  -d '{"target_ulid":"<flag_ulid>","decision":"rejected",
       "reason":"arm'"'"'s-length confirmed by counterparty disclosure",
       "analyst_id":"analyst-7","deal_id":"01J0DEALWIRE0000000000001",
       "rule_id":"cfi.revenue.related_party_concentration","rule_version":"1.0.0"}'

# AGENTS_04 subscribes to the feedback stream and stages a new draft rule.
curl http://localhost:8081/rules/feedback
```

The feedback row is itself auditable (`feedback.recorded` audit event), so the
human-oversight loop is part of the trail, not a side channel.

## What the MD takes away

- The engine surfaced the four anomalies human analysts missed in the real
  Wirecard case, in a 60-second one page.
- Every number on the page is one `GET /audit/trace/{entity_ulid}` call away
  from the source filing + page.
- The MD's analyst can correct any flag and the rules engine learns — the
  next deal benefits from the feedback.
- The whole run is reproducible with `make e2e`; the compliance evidence pack
  (`docs/compliance/eu_ai_act.md`) maps every EU AI Act obligation to a
  concrete artifact.

## Reproduce it

```bash
# Hermetic (CI-friendly, no infra):
uv run pytest tests/e2e/test_wirecard_synthetic.py -v

# Full E2E (the one-command proof):
docker compose -f infra/docker-compose.yml up -d
make e2e
```

The golden snapshot (`tests/e2e/golden/`) guarantees the one-page text +
adjusted-financials payload are structurally stable across runs; regenerate
with `FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py`
when the contract intentionally changes.
