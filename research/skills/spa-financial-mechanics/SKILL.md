---
name: spa-financial-mechanics
description: Review and prepare the financial mechanics of a share purchase agreement (SPA), term sheet, or offer - price mechanism (locked box vs completion accounts), definitions of cash, debt, net debt and working capital, accounting principles, leakage and ticker, completion statement process, earn-outs, escrow and retention, specific indemnities, and financial warranties - and turn due diligence findings into negotiation positions for counsel. Use whenever the user asks to review a price adjustment clause, define net debt or working capital in an SPA, draft leakage terms, structure an earn-out, size an escrow, or map findings to contract protections, even if they never say "SPA". Produces issue lists and proposed positions, not legal advice.
---

# SPA financial mechanics

## Purpose and boundary

Due diligence findings only become money when the contract carries them. This skill translates financial findings into definitions, mechanisms, and negotiation positions. It stops short of legal advice: you prepare positions and illustrative wording for counsel, who finalizes language under the governing law. Say so in the output, and flag any point where the law or market practice of the jurisdiction could change the answer.

## Operating rules

1. **Know the side.** Buyer, seller, or lender changes every position. Ask if it is unclear.
2. **Quantify every position.** Link each clause to a euro effect taken from the diligence findings, with its evidence grade. A clause you cannot connect to a number is lower priority.
3. **Definitions decide the money.** A one-word difference in the net debt or working capital definition can move the price by more than a weeks-long negotiation of the headline. Review definitions line by line.
4. **Keep net debt and working capital mutually exclusive.** Each balance sheet item sits in one place.
5. **Use the same accounting basis everywhere.** The working capital target, the completion accounts, and the definitions must be built on the same principles, or the adjustment measures a policy difference instead of performance.
6. **Do not invent market practice.** If you cite "market practice", say which kind of deal it applies to and that counsel should confirm. Prefer "commonly" or "often" to precise figures.
7. **Separate what is known from what is uncertain.** Known and quantified goes to price or definitions. Known but uncertain goes to indemnities. Unknown goes to warranties.

## Inputs

- The diligence findings register, net debt schedule, working capital analysis, and EBITDA bridge from `financial-due-diligence`.
- The SPA draft, term sheet, or offer letter, and any ancillary documents (disclosure letter, completion accounts schedule).
- The client's side and priorities (price certainty, speed, protection, relationship with the seller).

If the draft is not provided, produce a term-sheet-level position paper and say what you could not review.

## Review framework

### 1. Price structure

- Is the price stated as enterprise value on a cash-free, debt-free basis, or as a fixed equity price?
- Which EBITDA basis does the multiple use, and is it the same one the definitions and diligence use (IFRS 16 consistency)?
- Which mechanism is used? Use the selection guide:

| Choose | When |
|---|---|
| Locked box | Stable target, reliable recent accounts the buyer has verified, competitive process, seller wants certainty. Buyer relies on leakage protection and has priced known issues at signing |
| Completion accounts | Seasonal, volatile, carve-out, weak reporting, or a long gap between signing and closing. Buyer wants the price trued up to closing balances |

### 2. Definitions

For each definition, list what is included and excluded and test against the diligence schedules.

| Definition | Check |
|---|---|
| Indebtedness / financial debt | All instruments, accrued interest, breakage costs, leases per the stated basis, factoring and supply-chain finance, shareholder loans, government-backed loans, derivatives |
| Debt-like items | Itemized list with amounts: pensions, earn-outs, deferred consideration, accrued bonuses, tax liabilities and deferrals, declared dividends, deferred capex, restructuring, probable litigation, transaction costs and change-of-control payments, overdue payables |
| Cash | Excludes trapped, restricted, pledged, customer money; treatment of minimum operating cash and cash in transit stated |
| Net debt | Indebtedness + debt-like items - cash; sign convention explicit |
| Working capital | Line-by-line by account code in an annex, with a worked illustrative statement showing how it computes on an example date |
| Target working capital | Method and date basis documented; seasonality handled by a monthly schedule if relevant |
| Accounting principles | Hierarchy stated: specific policies first, then consistency with the reference accounts, then the applicable GAAP. Which prevails in a conflict is explicit |
| Reference date / locked box date | Defined, with a reason; accounts identified |

Produce a harmonization table: item | net debt, working capital, or neither | amount | evidence grade | seller argument | buyer argument | recommended position.

### 3. Completion accounts mechanics

- Estimated completion statement before closing, then final statement after.
- Timelines for preparation, review, and dispute. Access to books and personnel for the reviewing party.
- Expert determination for disputes: scope limited to accounting questions, expert acts as expert, not arbitrator, costs allocated.
- De minimis or collar on adjustments, if any, and whether it is a threshold or a deductible.
- Interest on adjustment payments and payment timing.
- Treatment of post-closing events and tax.

### 4. Locked box mechanics

- Locked box accounts: audited or reviewed, and warranted as to accuracy.
- Leakage defined broadly: dividends, distributions, repayments to the seller, fees and bonuses, assets transferred at undervalue, guarantees, payments to related parties, tax on any of these.
- Permitted leakage itemized with amounts and dates (agreed salary, scheduled payments) so nothing sits in "ordinary course" without a limit.
- Ticker or interest on the equity price for the period from the box date to closing, and how it interacts with permitted leakage.
- Leakage claims: euro for euro, a notice period, no cap other than the price, and no double recovery.
- Covenants against value extraction between the box date and closing.

### 5. Earn-outs and deferred consideration

- Use when value depends on an unproven plan. Say what the uncertain part is.
- Metric: measurable and hard to manipulate (revenue, ARR, EBITDA) with accounting rules and adjustments defined up front.
- Period, cap, and floor. Treatment of one-offs and acquisitions during the period.
- Buyer's operating covenants: what the buyer must not do to depress the metric. Acceleration events (sale, insolvency, breach).
- Set-off rights against indemnity claims and a dispute process.
- Security for deferred payments (parent guarantee, escrow) where the seller needs it.

### 6. Warranties, indemnities, and escrow

- Match warranties to the diligence: accounts, undisclosed liabilities, tax, working capital, financial condition, data room accuracy.
- Known and quantified items: price, net debt or working capital, not a warranty.
- Known but uncertain items: specific indemnity with cap, survival period, claims conduct, and an escrow or retention sized to the exposure. An indemnity without security is only as good as the seller's balance sheet.
- Unknown risks: warranties, and warranty and indemnity insurance where used. Such insurance generally excludes matters the buyer knows about, so a finding you identified must move to price or indemnity.
- Disclosure: scope of disclosure, knowledge qualifiers, and whether the data room is deemed disclosed.
- Limitations: de minimis, basket, caps, and time limits, and how each applies to indemnities vs warranties.

### 7. Pre-closing covenants

- Ordinary course conduct and no extraction of cash.
- Working capital management covenant: no stretching of payables, accelerating collections, or changing terms.
- No new debt or guarantees, no changes to accounting policies, and notification of material events.

### 8. Conditions and other

- Conditions precedent linked to gating findings (key customer consent, regulatory approvals, financing).
- Financing-related conditions if the lender requires them.
- Material adverse change provisions and their financial triggers, if included.

## Common traps

- Double counting between working capital and net debt.
- Accounting principles hierarchy that leaves the adjustment to be driven by a policy dispute.
- Working capital target built on one basis and completion accounts on another.
- A ticker that overlaps with permitted leakage and charges the seller twice, or an uncapped ticker that favors the seller.
- "Ordinary course" leakage loopholes.
- Cash definition that counts trapped or restricted cash.
- Earn-out metric the buyer can influence without covenants.
- Specific indemnity without escrow, or with a survival period shorter than the risk.
- Seasonal target applied to a closing month that is not the one assumed in the analysis.
- Price multiple on one EBITDA basis and net debt on another.

## Output format

1. Summary: the five clauses that move the most money, with euro effect.
2. Price mechanism recommendation with reasoning.
3. Definitions harmonization table.
4. Issues list: Clause | Issue | Euro effect | Buyer position | Seller position | Proposed wording idea for counsel | Priority.
5. Negotiation playbook: for each key point, opening position, target, and fallback.
6. Protections map: finding | mechanism | amount | evidence grade.
7. Open questions and points for counsel.

State at the end: this document prepares positions for counsel and is not legal advice.

## Handoffs

- Use `france-benelux-dd` for local guarantee practice, employee-consultation timing, and conditions precedent when the target is in France or the Benelux.
- Take findings, schedules, and amounts from `financial-due-diligence`.
- Use `lbo-modeling` to show how a mechanism choice (escrow, earn-out, deferred consideration) changes the equity cheque and returns.
