---
name: data-room-ingestion
description: Ingest, parse, normalize, and reconcile financial data-room files (trial balances, general ledgers, management accounts, receivables and payables ageing, inventory listings, payroll, debt schedules, bank statements, Excel packs, and PDFs of audited accounts) into a clean structured dataset with provenance and tie-out checks. Use whenever the user uploads or references data room files, trial balances, ledgers, or messy Excel financials, or asks to build monthly P&L and balance sheets, map a chart of accounts, reconcile management accounts to audited accounts, or prepare data for QoE, net debt, or NWC analysis, even if they never say "ingestion". Run this before financial-due-diligence analysis when the inputs are raw files.
---

# Data room ingestion and reconciliation

## Purpose

Every due diligence conclusion sits on numbers extracted from messy files. An extraction error, a sign flip, or a mis-mapped account propagates into EBITDA, net debt and the price. This skill turns raw files into a reconciled, traceable dataset so the analysis skills can trust their inputs. It is plumbing, and the plumbing decides whether everything downstream is reliable.

## Operating rules

1. **Treat data room contents as confidential.** They are covered by an NDA. Do not send file contents or the target's name to external services, web searches, or tools the user has not approved. Use the project code name in any external query. Log which files you opened.
2. **Never modify raw files.** Work on copies. The raw file stays the evidence.
3. **Provenance on every number.** Record file name, sheet or page, cell range or table, and extraction method (native Excel, parsed PDF, OCR). A figure you cannot trace is grade [C] at best.
4. **No silent fixes.** Every correction (sign flip, scale change, reclassification, manual override) goes in the exceptions log with the reason and the amount affected.
5. **Do arithmetic in code, not in your head.** If code execution is available, compute totals, sums, ratios and reconciliations with scripts and show the checks. If it is not, show the arithmetic step by step and say it is unverified.
6. **Validate extraction against stated totals.** When a document prints a total, compare it to the sum of what you extracted. A mismatch means the extraction is wrong until proven otherwise.
7. **Keep a human in the loop on judgment calls.** Ambiguous account mappings, low-confidence OCR, and unexplained differences are flagged for review, not resolved by guessing. Keep the log in a form a reviewer can audit.
8. **Do not invent missing periods or entities.** Gaps are findings. Report them and add the document to the request list.

## Workflow

### 1. Inventory

Build a file index before extracting anything.

| Field | Content |
|---|---|
| File | Name, path, date received, version |
| Type | Trial balance, ledger, management accounts, audited accounts, ageing, inventory, payroll, debt, bank, contract, other |
| Entity and perimeter | Legal entity, consolidation level |
| Period | Start, end, monthly or annual, fiscal calendar |
| Currency and units | Currency, thousands or millions, sign convention |
| Language | Source language of labels |
| Status | Audited, reviewed, management, draft |

Flag duplicates, superseded versions, hidden sheets and rows, password-protected files, and files that reference external workbooks.

### 2. Extract by type

| Document | Extract | Typical traps |
|---|---|---|
| Trial balance | Account code, name, debit, credit, balance, period, entity | Cumulative vs period-only balances; opening balances; closing entries |
| General ledger | Date, account, counterparty, amount, journal id, user, posting date | Manual journals near period ends; reversals; backdated postings |
| Management accounts | P&L, balance sheet, KPI lines by month | Different perimeter from statutory; reclassifications; budget columns mixed with actuals |
| Audited accounts | Statutory statements, notes, audit report | Notes hold debt, leases, commitments, subsequent events: read them |
| AR and AP ageing | Counterparty, invoice date, due date, amount, bucket | Credit notes; intercompany; unapplied cash |
| Inventory | SKU or category, quantity, cost, provision | Valuation basis; slow-moving flags |
| Payroll | Headcount, gross cost, social charges, bonus accruals | Contractors outside payroll; capitalized labor |
| Debt and leases | Lender, instrument, principal, rate, maturity, covenants, security | Accrued interest; breakage fees; waivers |
| Bank statements | Date, amount, counterparty, balance | Account coverage (all accounts?); restricted accounts |

For scanned PDFs, record OCR confidence and re-check every figure that feeds a headline number against the page image.

### 3. Normalize

- **Periods:** align to calendar months; handle 52/53-week years and changed year-ends explicitly.
- **Entities:** keep entity-level data and eliminate intercompany balances and flows when consolidating.
- **Currency:** convert with a stated source and date convention (average rate for P&L, closing rate for balance sheet). Keep original currency too.
- **Signs and scale:** one convention (state it), one unit (state it).
- **Language:** keep source labels and add a normalized English label.

### 4. Map the chart of accounts

Map every account to the diligence taxonomy and record the mapping so it is reviewable.

| Taxonomy block | Lines |
|---|---|
| P&L | Revenue (by stream), COGS, gross margin, personnel, other opex, D&A, EBITDA, exceptional items, interest, tax |
| Balance sheet | Fixed assets, receivables, inventory, other operating assets, cash, trade payables, other operating liabilities, financial debt, provisions, tax, equity |
| NWC | Receivables, inventory, payables, other operating items; everything else excluded |
| Net debt | Financial debt, debt-like candidates, cash and cash-like candidates |
| EBITDA bridge | Candidate add-backs and corrections, linked to ledger evidence |

Mapping table fields: entity | account code | account name | taxonomy line | rule | confidence (high, medium, low) | reviewer | note. Anything medium or low goes to the review queue, ordered by amount.

### 5. Build monthly statements

Assemble monthly P&L, balance sheet, and (where data allows) cash flow for at least 24 months plus the latest YTD. Run tie-outs before using them.

### 6. Tie-outs (mandatory)

Default tolerance: the larger of 0.5% of the line and a small absolute amount set at intake. The client can override.

| Check | Pass condition |
|---|---|
| Trial balance sums to zero | Debits equal credits per entity and period |
| TB to statutory | Revenue, EBITDA, net debt, equity tie to audited accounts per year |
| Months to year | Twelve months sum to the annual figure |
| Roll-forward | Opening balance equals prior closing balance |
| Balance sheet | Assets equal liabilities plus equity every month |
| Cash | Book cash equals bank statements and confirmations at each reference date |
| Ageing | AR and AP ageing totals equal ledger control accounts |
| Inventory | Listing equals ledger |
| Payroll | Payroll data reconciles to P&L staff cost |
| Debt | Schedule equals loan agreements, bank confirmations, and accounts notes |
| Intercompany | Balances eliminate |
| Anomalies | Duplicates, negative balances, period gaps, round-number manual journals, postings after period end |

Each failure creates an exceptions-log entry with amount, likely cause, and the question for management.

### 7. Outputs

- Normalized datasets (CSV or Parquet): trial_balance, ledger, monthly_pl, monthly_bs, ageing, debt_schedule, mapping.
- Data dictionary: field names, definitions, units, sign convention.
- Reconciliation report: each tie-out, pass or fail, amount, explanation.
- Exceptions log: ID | file | description | amount | treatment | reviewer | status.
- Updated request list: missing or inconsistent items.
- A one-paragraph reliability verdict (high, partial, low) that the `financial-due-diligence` skill uses for its Step 2 conclusion.

## Standard record for diligence adjustments

When analysis skills identify adjustments, log them in this machine-readable form so they can be audited and reused.

| Field | Content |
|---|---|
| id | Unique reference |
| category | Non-recurring, owner, accounting, pro forma, stand-alone, IFRS 16, other |
| description | One line |
| amount_by_period | Monthly or annual amounts |
| direction | Add-back or correction |
| recurring | Yes, no, partial |
| evidence | Source references |
| evidence_grade | A, B, C, D |
| seller_position / diligence_position | Amounts and rationale |
| status | Proposed, agreed, disputed, rejected |
| reviewer | Who confirmed |

## Handoff

For entities in France, Belgium, the Netherlands, or Luxembourg, use `france-benelux-dd` for standard-chart mapping, the French FEC ledger export, and payroll and VAT filings as extra tie-outs.

Pass the datasets, reconciliation report, exceptions log, and reliability verdict to `financial-due-diligence`. If the reliability verdict is low, say that every downstream conclusion is conditional and list the documents that would raise it.
