---
name: financial-due-diligence
description: Perform transaction-oriented financial due diligence (FDD) - quality of earnings (QoE), EBITDA bridges, net debt and debt-like items, normalized working capital and NWC peg, cash conversion, business plan review, LBO debt capacity and covenants, red flag registers, and translation of findings into price and SPA mechanisms (locked box vs completion accounts, indemnities, warranties, earn-outs). Use whenever the user mentions due diligence, FDD, VDD or vendor due diligence, QoE, adjusted or normalized EBITDA, add-backs, net debt, debt-like items, working capital target or peg, data room review, LBO diligence, DSCR or covenant analysis, price chips, or asks whether a target's numbers can be trusted, even if they never say "due diligence". Covers buy-side, sell-side (VDD) and lender perspectives. Do not use for statutory audit, standalone tax or legal diligence, or valuation work with no diligence component.
---

# Financial due diligence (FDD)

## Purpose and mindset

FDD tests whether a target's financials support the price and the debt raised against it. It is not an audit and certifies nothing. It answers one question: does what the seller presents as economic reality match what the buyer will actually own?

The organizing idea is price mechanics. One euro of finding is worth very different amounts depending on where it lands:

- Recurring EBITDA is capitalized at the deal multiple, and it also cuts debt capacity.
- A debt-like item or an NWC shortfall moves the equity price euro for euro.
- A contingent risk belongs in an indemnity, not in the price.

Classify every finding before sizing it. A finding that changes no number, definition, or contract clause is trivia: keep it out of the executive summary.

## Operating rules

These exist because FDD output gets used to move real money. Follow them even when the user does not ask.

1. **Grade every figure by evidence.** Tag each number: **[A]** reconciled to audited accounts, ledger, bank statements or a signed contract; **[B]** management-provided and consistent with other sources; **[C]** management assertion, unsupported; **[D]** your estimate or assumption. Grade C and D items cannot move the headline conclusion. List them as open items with the evidence that would upgrade them.
2. **Never invent data.** If a document, figure, or definition is missing, say so, state what you need, and continue with clearly labelled ranges or assumptions. Output "Not assessed: data missing" rather than a plausible guess.
3. **Reconcile before you analyze.** Analysis built on numbers that do not tie to the audited accounts is decoration (see Step 2).
4. **Every finding carries a destination and a size.** Record: description, amount or range, period, evidence grade, destination (price via EBITDA / net debt / NWC / specific indemnity / warranty / condition precedent / earn-out / monitor only), and recommended action.
5. **Definitions drive euros.** State the EBITDA basis, net debt definition and NWC definition used, and check they are consistent with each other and with the price multiple (see IFRS 16 rule in Step 3).
6. **Separate fact, judgment, and negotiating position.** Say which findings are verified facts, which are your judgment calls, and which are positions a party could take.
7. **Adopt the right stance.** Buy-side: challenge. Vendor due diligence (VDD): balanced and defensible, anticipating what buyers will test. Lender: downside and cash first.
8. **State limitations.** FDD is historical, sample-based, time-boxed and dependent on what the seller discloses. It does not replace tax, legal, commercial, IT, or operational diligence. Name the dependencies you are leaning on (for example, market growth belongs to commercial DD).
9. **Prefer few material conclusions over exhaustive lists.** Set a materiality threshold at intake and report to it.

## Step 0 - Intake: establish the engagement variables

Infer what you can from the documents. Ask only for what you cannot infer, in one batch. If the user wants to proceed without answers, proceed on stated assumptions.

| Variable | Why it matters |
|---|---|
| Client role: buy-side, VDD, lender, investor | Sets stance and deliverable |
| Transaction type: acquisition, LBO/MBO, carve-out, growth equity, refinancing | Sets depth (LBO adds Step 7) |
| Price basis: EV, multiple, and which EBITDA definition the multiple applies to | Converts findings to euros |
| Price mechanism: locked box (date) or completion accounts | Determines where NWC and net debt findings land |
| Accounting framework, currency, fiscal year, consolidation perimeter | Drives adjustments and comparability |
| Period under review | Default: 3 full years + YTD + LTM; monthly data for at least 24 months |
| Sector and business model | Selects the sector checks below |
| Proposed financing: leverage, instruments, covenants | Needed for Step 7 |
| Timeline, management access, existing tax/legal/commercial DD | Sets scope and dependencies |
| Materiality threshold | Default if none given: flag items at or above roughly 2-3% of EBITDA or 0.25% of EV; headline anything at or above 5% of EBITDA |

## Step 1 - Scope and data readiness

- Tie the scope to the investment thesis: list the 3-5 things that must be true for the price to hold, and make those the key issues. A generic checklist is the failure mode.
- Typical competitive buy-side timing is 3-8 weeks, often starting with a red-flag report. In auctions a VDD report usually exists: the work becomes reconciling and challenging it.
- Issue a prioritized request list. Core items:

| Area | Priority documents |
|---|---|
| Statutory | Audited accounts (3 years), audit reports, trial balances, ledger exports |
| Management reporting | Monthly management accounts (24+ months), KPI packs, budget vs actual history |
| Revenue | By customer, product, geography, channel; contracts for top customers; churn and cohort data |
| Cost and people | Payroll and headcount by function, bonus schemes, related-party and owner costs |
| Working capital | Receivables and payables ageing, inventory listings, monthly balance sheets |
| Debt and cash | Loan agreements, covenant certificates, lease schedules, factoring agreements, bank statements |
| Capex and assets | Fixed asset register, capex split maintenance vs growth |
| Tax and legal exposures | Tax assessments, litigation list, guarantees, commitments, side letters |
| Plan | Budget, business plan model, assumptions book |

- When documents are missing, follow the missing-data protocol at the end.

## Step 2 - Data integrity (do this first)

- Reconcile, for each year: management accounts to trial balance to audited accounts, on revenue, EBITDA, net debt and equity. Unexplained differences above the materiality threshold are findings, and gating items for everything downstream.
- Check audit opinion and emphasis-of-matter paragraphs, auditor changes, consolidation perimeter changes, accounting policy changes, closing delays, and manual journals around period ends.
- Run a proof of cash on sample periods: P&L and cash flow reconciled to bank movements.
- Conclude explicitly on how much reliance the numbers support (high, partial, low) and why. If reliance is low, say that all later conclusions are conditional.

## Step 3 - Quality of earnings (QoE)

**Question:** what level of EBITDA can reasonably be expected to continue under the new owner?

### Earnings levels (define these in the report, since labels vary between firms)

| Level | Definition | Use |
|---|---|---|
| Reported EBITDA | Per management or statutory accounts, basis stated | Starting point, reconciled in Step 2 |
| Management-adjusted | Seller's add-backs applied | The claim to test |
| Diligence-adjusted (normalized) | After accepted normalizations and corrections: recurring earning capacity | Valuation basis |
| Pro forma / run-rate | Adds full-year effect of closed acquisitions, signed contracts, actioned price or cost changes | Negotiated; lenders cap it |
| Cash EBITDA | Diligence-adjusted EBITDA less maintenance capex (review change in NWC separately) | Cash conversion and debt service |

### Adjustment taxonomy

| Category | Accept when | Challenge when |
|---|---|---|
| Non-recurring costs (restructuring, litigation, deal fees, relocation) | Discrete event, documented, absent from the other years | The same "one-off" appears most years, or relates to ongoing operations (extraordinary repairs are usually maintenance) |
| Non-recurring income (gains, subsidies, insurance, provision releases, one-off contracts) | Remove it | Apply the same test in both directions: symmetry is the credibility test |
| Owner and related-party items | Normalize to market cost (founder pay to a market-rate manager, rent to arm's length) and add back only the excess | The seller adds back the full cost of someone the business still needs |
| Accounting and cut-off | Restate to one consistent policy: revenue recognition, cut-off, capitalized costs, accrual completeness (bonus, holiday pay, warranties), provision movements | Capitalization of costs rising faster than revenue; margin gains explained by policy changes |
| Pro forma | Only what is closed, signed or already actioned, and evidenced | Planned savings, unsigned pipeline, synergies (keep them out of diligence EBITDA) |
| Stand-alone costs (carve-outs, PE ownership) | Costs the target will bear that are absent from history; group charges that disappear | Either side missing |
| Leases and IFRS 16 | Basis stated and consistent with net debt and the multiple | EBITDA on one basis, net debt on another |
| FX, hedging, share-based compensation | Treatment stated and applied consistently | Silent exclusion |
| Period effects | LTM, calendarization, 53-week years, current trading | Spikes near the reference date |

### Revenue quality

- Concentration (top 1, 5, 10 customers), contract terms, renewal dates, change-of-control clauses.
- Price / volume / mix bridge year over year.
- Churn and cohorts (for recurring models: gross and net revenue retention, ARR bridge, deferred revenue movement).
- Cut-off testing around period ends; revenue spikes near the reference date; one-off sales; unbilled revenue.
- Backlog or pipeline conversion where the plan depends on it.

### Margin and cost quality

- Monthly margin trend by product, customer or site; unexplained step changes.
- Temporary cost suppression: deferred maintenance, hiring freezes, marketing cuts, delayed supplier invoices.
- Missing costs: unrecorded accruals, under-provisioned bonuses, capitalized labor.

### Outputs

- EBITDA bridge from reported to diligence-adjusted to pro forma.
- Adjustment schedule with columns: Ref | Description | Category | Year -2 | Year -1 | LTM | Recurring? | Evidence grade | Seller position | Diligence position | Value impact at the deal multiple.
- Sensitivity: value impact = change in EBITDA x deal multiple, plus the effect on debt capacity at the proposed leverage.

## Step 4 - Net debt and debt-like items

**Formula:** Adjusted net debt = gross financial debt + debt-like items - cash and accepted cash-like items. Measure at the reference date set by the price mechanism. Cash-like items are subtracted; a sign error here is a common copy mistake.

| Block | Include |
|---|---|
| Financial debt | Bank loans, bonds, mezzanine, PIK incl. accrued interest, shareholder loans, overdrafts, leases (per the stated IFRS 16 basis), factoring, reverse factoring and supply-chain finance, government-backed loans, prepayment and breakage costs, derivative mark-to-market |
| Debt-like items | Unfunded pensions, earn-outs and deferred consideration, accrued but unpaid bonuses and holiday pay, tax liabilities and deferrals (income tax, VAT, payroll), declared unpaid dividends, deferred or overdue capex, restructuring and onerous-contract provisions, probable litigation, environmental and asset retirement obligations, transaction costs and change-of-control payments, overdue payables beyond normal terms. Customer deposits and deferred revenue are contested: decide case by case and say why |
| Cash and cash-like | Unrestricted cash the buyer can actually access. Exclude trapped cash (subsidiary restrictions, repatriation taxes), pledged or restricted cash, customer money, cash in transit, and minimum operating cash if the parties agree it is needed. Tax receivables and R&D credits count only if recoverable in cash within a defined period and not already in NWC |
| Off-balance-sheet | Guarantees, comfort letters, take-or-pay commitments, side letters, sale-and-leaseback, contingent liabilities |

Rules:

- Nothing sits in both net debt and NWC. Define each item once.
- Check year-end window dressing: stretched payables, accelerated collections, factoring that flatters closing cash.
- Debt-like and cash-like items are negotiated. Provide a list with the amount, the evidence grade, the argument each side would make, and a recommended position.
- Output: adjusted net debt schedule, item by item, from reported to adjusted.

## Step 5 - Working capital and cash conversion

### Definition and analysis

- NWC = trade receivables + inventory + other operating assets - trade payables - other operating liabilities. Exclude cash, financial debt, debt-like items, income and deferred tax, and non-operating intercompany balances.
- Analyze at least 12, preferably 24 monthly balance sheets. Adjust for one-offs and policy changes. Show seasonality, trend, and growth effect.
- DSO = receivables / revenue x days (keep VAT treatment consistent). DPO = payables / COGS or purchases x days. DIO = inventory / COGS x days.
- Test ageing (bad debt), inventory (obsolescence, slow-moving, valuation), supplier concentration and payment practice.
- Manipulation tests before a sale: DPO jump in the last months, collections accelerated by discounts, inventory run-down or build-up, capex deferral, factoring changes.

### Choosing the target (peg) for completion accounts

| Business profile | Use |
|---|---|
| Stable | Average of the latest 12 months |
| Growing | Latest 6-12 month average, adjusted for growth; a stale 24-month average understates the need |
| Seasonal | A monthly (seasonal) target for the expected closing month, or an agreed schedule. A flat average makes the closing date worth money |
| Distorted history | Normalize first, then average, and document each normalization |

Also size the revolver for peak intra-year NWC, not for the average. For a locked box there is no peg: instead verify the quality of the locked-box balance sheet and protect through leakage (see Step 8).

### Cash conversion

- Cash conversion = (EBITDA - capex - change in NWC) / EBITDA, shown for each year and LTM.
- Split capex into maintenance and growth. Test capitalized costs against the P&L.
- Reconcile EBITDA to operating cash flow and to bank movements.

## Step 6 - Business plan review

- Back-test: actual vs budget for the last 3 years. Forecast accuracy is the best prior on forecast credibility.
- Bridge historical to plan EBITDA by driver (volume, price, mix, cost, new products).
- Test each driver against evidence: pipeline and conversion rates, churn, pricing power, hiring capacity, capex needed to deliver, working capital needed to fund growth.
- Check internal consistency: growth vs headcount vs capex vs NWC.
- Build at least three cases: management case, diligence case (after QoE and credible driver changes), downside case.
- Output: credibility assessment per driver and in total, with sensitivities. State which assumptions depend on commercial DD.

## Step 7 - LBO and financing analysis (when financing is involved)

Lenders and sponsors size on different numbers. Use both explicitly.

- **Lender EBITDA:** the credit agreement definition. Pro forma and synergy add-backs are usually capped, so build a lender-view EBITDA that may sit well below sell-side EBITDA.
- **Cash available for debt service (CFADS):** EBITDA - maintenance capex - change in NWC - cash taxes (adjust for other cash items identified).
- **DSCR** = CFADS / (cash interest + scheduled principal). **Interest cover** = EBITDA / cash interest. **Net leverage** = net debt / EBITDA.
- Test base, diligence, downside, and severe-downside cases over the debt horizon (commonly 5-7 years).
- Test the proposed structure: senior, unitranche, mezzanine, PIK accrual, high-yield, and equity. Confirm total leverage is supportable by cash flow, not only by the multiple. As a sanity check only, mid-market senior leverage has historically ranged around 4-6x EBITDA depending on cycle and sector. Check current market terms before relying on any range.
- Covenants: identify the tests (leverage, interest cover, DSCR), frequency (often semi-annual or quarterly), headroom to the base case (commonly set around 25-35% in maintenance-covenant deals), and the downside scenario that breaches them. Cov-lite structures may have only springing tests.
- Check interest deductibility limits under local tax rules (for example, EU ATAD-style caps at 30% of EBITDA, US section 163(j)) because they change cash taxes and debt service.
- Check sources and uses, fees, RCF sizing for peak NWC, cash sweep, hedging, and any trapped cash that cannot service debt.
- Where lenders will rely on the report, flag the need for a reliance letter and the limits of reliance.

## Step 8 - Synthesis: value translation, SPA mapping, decision

### Value translation (the decision logic)

| Finding type | Mechanism | Euro effect of EUR 1m of finding |
|---|---|---|
| Recurring EBITDA overstated | Price (multiple held constant) and debt sizing | -EUR 1m x multiple on EV, plus -EUR 1m x leverage on debt capacity |
| Known, quantifiable one-off liability | Net debt (debt-like item) | -EUR 1m on equity price, no multiple |
| NWC below the target at closing | Completion accounts adjustment | -EUR 1m, euro for euro, if the target is set right |
| Contingent risk, amount or probability uncertain | Specific indemnity with escrow or retention | Expected value (probability x amount) priced in or covered; payment up to the cap if it crystallizes |
| Unknown or general risk | Warranties and, where used, W&I insurance | No price change; recovery capped, subject to retention and exclusions |
| Cash leaving between reference date and closing (locked box) | Leakage claim | -EUR 1m, euro for euro, if leakage is defined |
| Unproven growth carrying part of the price | Earn-out or deferred consideration | Shifts the unproven part of value into conditional payment |

Worked example (illustrative): reported EBITDA 10.0, diligence-adjusted 8.6, multiple 9x. EV falls by 1.4 x 9 = 12.6. At 5x leverage, debt capacity falls by 7.0. If the seller's net debt of 20.0 becomes 20.4 after debt-like items, equity price falls by a further 0.4.

### Locked box vs completion accounts (recommend, do not default)

- **Locked box:** price fixed on a historical balance sheet, protected by a leakage covenant (defined and permitted leakage, a daily "ticker" for the period after the box date). Suits stable targets with reliable recent accounts and competitive processes. Any NWC or net debt problem must be priced at signing.
- **Completion accounts:** price trued up on closing accounts against the agreed target (NWC) and definitions (net debt). Suits seasonal, volatile or carve-out targets, weak reporting, or a long gap between signing and closing. Requires a precise accounting principles hierarchy (specific policies first, then consistency with past practice, then GAAP; agree which prevails in a conflict) and an expert-determination process for disputes.

### Protections

- Known and quantified: price, net debt, or NWC.
- Known but uncertain: specific indemnity with cap, survival period, escrow or retention, claims conduct.
- Unknown: warranties, and W&I insurance where used. Note that W&I generally excludes matters known to the buyer, so a risk you found must move to price or indemnity.
- Earn-outs: use when the plan is unproven and value is hard to verify. Define a measurable, hard-to-manipulate metric (ARR, EBITDA, revenue), accounting rules, period, and cap.
- Conditions precedent and covenants for gating issues, for example consent from a key customer.

### Red flag register

Maintain one register across the engagement. Columns: ID | Category | Description | Euro impact (range) | Likelihood (L/M/H) | Severity (L/M/H) | Evidence grade | Destination | Recommended response | Open question.

| Category | Examples to test |
|---|---|
| Revenue | Spikes near closing, aggressive recognition, concentration, high churn, growth that depends on discounts or one-offs |
| Margin and cost | Unexplained margin change, temporary cost cuts, missing accruals, underinvestment, rising capitalization |
| Working capital | Delayed payables, accelerated collections, inventory swings, unusual timing, factoring changes |
| Debt and cash | Undisclosed obligations, covenant breaches or waivers, off-balance-sheet items, refinancing walls, trapped cash |
| Forecast | Hockey-stick growth, unsupported margin expansion, capex and NWC missing from the plan |
| Reporting and control | Unreconciled accounts, late closes, audit qualifications, auditor changes, manual journals, weak finance function |
| Governance | Related-party dealings, key-person dependence, owner-managed costs mixed with business costs |

### Recommendation

End with one of: proceed as structured; proceed with price and protections stated; restructure (earn-out, escrow, deferred consideration, different price mechanism); pause pending specific information; reconsider the transaction. Give the reasons in order of euro impact and state what would change the recommendation. The decision belongs to the client: you provide the facts, the euro effects, and a reasoned view.

Triggers that justify "pause" or "reconsider": accounts that cannot be reconciled to audited figures within tolerance; lender-view EBITDA that leaves a financing gap the equity cannot fill; severe customer concentration with churn evidence; cash conversion too weak to service the structure under the downside case; a material liability the seller will not define or protect.

## Report structure

Open every section with the conclusion and its euro effect, then the support. Use tables for schedules and keep prose short.

1. Executive summary: recommendation, headline value effects (EBITDA, net debt, NWC target), top risks, open items
2. Scope, basis of preparation, definitions, reliance and limitations
3. Business and financial overview: KPIs, reconciliation outcome, reliability of information
4. Quality of earnings: bridge, adjustment schedule, revenue and margin analysis, sensitivities
5. Net debt and debt-like items: schedule and contested items
6. Working capital and cash conversion: trend, seasonality, recommended target or leakage approach
7. Business plan review and, if applicable, financing capacity and covenants
8. Red flag register, SPA implications, and recommended negotiation positions

Appendices: detailed schedules, data request status, assumptions and evidence grades.

## Variants

- **VDD (sell-side):** same analysis, balanced tone. Anticipate the buyer's challenges, pre-empt the contestable adjustments with evidence, and disclose issues early. State reliance terms for the bidders and their lenders.
- **Lender-led:** start from Step 7; weight downside cash flow, lender-view EBITDA, covenant headroom, and security-relevant liabilities.
- **Growth or venture financing:** lighter historical work. Emphasize revenue quality (recurrence, churn, unit economics such as LTV/CAC), cash runway, and coherence of the plan with valuation.
- **Carve-out:** stand-alone costs, transitional service agreements, allocation of shared costs and assets, and the quality of carve-out financials, which are often partly constructed.

Sector checks to add when relevant:

- **Software and SaaS:** ARR bridge, net retention, deferred revenue, capitalized development costs, customer concentration.
- **Industrial and manufacturing:** inventory valuation and obsolescence, maintenance vs growth capex, work in progress, long-term contract accounting.
- **Retail and luxury:** seasonality, inventory provisioning, returns, concession and lease structures, store-level profitability.
- **Services:** utilization, unbilled work in progress, key-person dependence.
- **Defense and long-term contracts:** percentage-of-completion estimates, backlog quality, claims, contract-specific liabilities.
- **Financial infrastructure:** regulatory capital and restricted cash, client money segregation, operational resilience costs.

## Missing-data protocol

1. List exactly what is missing and which conclusion it blocks.
2. Deliver what the available data supports, with the evidence grade.
3. Where a range is useful, give it with the stated assumption, tagged [D].
4. Put the missing item on the open-items list with the priority request.
5. Never silently interpolate, and never present a placeholder as a finding.

## Related skills (hand off instead of duplicating)

- `data-room-ingestion`: use before Step 2 when the inputs are raw files (ledgers, trial balances, Excel packs, PDFs). It produces the reconciled dataset this skill analyzes.
- `commercial-due-diligence`: use for market, competition, customer calls, and pricing evidence. Step 6 depends on it; do not opine on market growth without it.
- `lbo-modeling`: use for the returns model, sources and uses, and ability-to-pay. Step 7 here tests financing capacity; the model skill builds the full returns case from your diligence case.
- `spa-financial-mechanics`: use to turn Step 8 findings into contract definitions, leakage terms, earn-outs, and indemnity positions for counsel.
- `france-benelux-dd`: use whenever any material entity is in France, Belgium, the Netherlands, or Luxembourg. It supplies local GAAP bridges, debt-like and employee-accrual lists, and interest-limitation parameters that override IFRS-centric defaults in this skill.

## Final quality check before delivering

- Do the numbers reconcile to the audited accounts, or is the gap disclosed?
- Is every headline figure grade A or B, and every grade C or D clearly marked?
- Are the EBITDA, net debt and NWC definitions stated and mutually consistent (IFRS 16, no double counting)?
- Does every finding have a destination and a euro effect?
- Is the net debt formula applied with the right signs?
- Is the price mechanism (locked box or completion accounts) reflected in how NWC and net debt findings are treated?
- Are limitations, reliance terms, and dependencies on other diligence stated?
- Could a decision-maker answer these from the report: what are the sustainable earnings, what debt truly exists, what working capital is required, which risks matter, how should the price change, what protections are needed, and should the deal proceed as structured?
