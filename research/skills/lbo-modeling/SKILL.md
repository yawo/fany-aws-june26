---
name: lbo-modeling
description: Build, audit, and interpret leveraged buyout (LBO) models and returns analysis - sources and uses, operating build, debt schedule with cash sweep and PIK, returns (IRR, MOIC), entry and exit sensitivities, ability-to-pay, value-creation bridge, and management equity. Use whenever the user mentions an LBO model, paper LBO, returns analysis, IRR or MOIC, sources and uses, debt schedule, entry or exit multiple, ability to pay, sponsor case, or asks what a sponsor can pay or earn on a target, even if they never say "LBO". Not for diligence of the target's historical financials (use financial-due-diligence) or standalone valuation work.
---

# LBO modeling and returns

## Purpose

An LBO model answers two questions: what can the sponsor pay, and what does it earn under stated assumptions? The model is a tool for finding out what must be true for the deal to work. A model that outputs a pleasing IRR without exposing its dependencies has failed.

## Operating rules

1. **Inputs come from diligence, with provenance.** Take entry EBITDA, net debt, NWC target, capex and the operating cases from `financial-due-diligence` outputs. If an input is a sponsor assumption, tag it [D] and show it separately. Sell-side EBITDA is never the model's starting point for debt sizing.
2. **Separate inputs, calculations, and outputs.** No hardcoded numbers inside formulas. One assumptions block, one calculation block, one outputs block.
3. **Integrity checks are part of the deliverable.** Sources equal uses; the balance sheet balances every period; cash never falls below minimum without drawing the revolver; no debt balance goes negative; the circularity breaker works. Show check results, not just the outputs.
4. **Run the same structure under several cases.** At minimum: sponsor case, diligence case, lender case, downside. Differences in IRR across cases are the point.
5. **Compute in code or in a spreadsheet with live formulas.** Do not do the arithmetic mentally. If you deliver a spreadsheet, use formulas and an Inputs tab and a Checks tab.
6. **State every convention.** Closing date, stub period, EBITDA basis (IFRS 16), interest calculation basis, tax treatment, exit timing. Unstated conventions cause irreproducible numbers.
7. **Do not present a point estimate.** Always pair headline returns with a sensitivity table and the downside case.

## Inputs checklist

| Block | Inputs |
|---|---|
| Entry | Entry multiple and the EBITDA basis it applies to; EV; target adjusted net debt and NWC adjustment at closing; closing date |
| Operating | Revenue growth, margins, maintenance and growth capex, NWC (days or percent of revenue, with seasonality if relevant), tax rate and interest-deductibility rules, one-off costs |
| Financing | Tranches (senior, unitranche, mezzanine, PIK, revolver), amounts, margin and base rate, fees, amortization, maturity, call protection, sweep percentage, covenants, hedging |
| Equity | Sponsor equity, management rollover, sweet equity or ratchet, vendor loan, minimum cash |
| Fees | M&A, financing (capitalized and amortized), other |
| Exit | Exit year, exit multiple and basis, exit costs, management dilution |

## Build sequence

### 1. Sources and uses

| Uses | Sources |
|---|---|
| Equity purchase price (EV less adjusted net debt) | Senior and other debt tranches |
| Refinancing of target debt | Revolver drawn at closing |
| Transaction and financing fees | Sponsor equity |
| Cash to balance sheet (minimum cash) | Management rollover, vendor loan |

Sources must equal uses. Show equity contribution as a percentage of total sources and total leverage at closing on the lender-view EBITDA.

### 2. Operating build

Project revenue, EBITDA, D&A, capex, and NWC by period (annual for a paper model, quarterly or monthly when seasonality drives the revolver). Link NWC to the target set in diligence and size the revolver for the peak, not the average.

### 3. Cash flow and debt waterfall

Order of application each period:

1. Cash from operations = EBITDA - cash taxes - change in NWC - capex - other cash items.
2. Cash interest and fees on all tranches.
3. Mandatory amortization.
4. Revolver draw or repayment to hold minimum cash.
5. Cash sweep of excess cash according to the facility terms.
6. Optional prepayment, dividends, or cash build as stated.

PIK interest accrues to principal and is not paid in cash. Capitalized financing fees amortize through the P&L as a non-cash charge.

Interest basis: default to opening balances to avoid circularity. If you use average balances, add an explicit circularity switch and a breaker, and test that the model converges.

### 4. Tax

Compute cash tax on taxable profit after interest deduction, subject to the local interest-limitation rule (for example EU ATAD-style caps at 30% of tax EBITDA, or US section 163(j)). Carry forward disallowed interest and tax losses as the rules allow. Confirm treatment of acquisition goodwill and fees with a tax adviser. For targets in France, Belgium, the Netherlands, or Luxembourg, take the interest-limitation parameters from `france-benelux-dd` and apply them at the right entity or group level.

### 5. Exit and returns

- Exit EV = exit multiple x exit-year EBITDA on the stated basis.
- Exit equity = exit EV - net debt at exit - exit costs, then apply management dilution.
- MOIC = sponsor exit proceeds / sponsor equity invested.
- IRR from dated cash flows (XIRR) when there are interim dividends or irregular dates; periodic IRR only when flows are annual and regular.
- Report sponsor returns and management returns separately.

### 6. Ability to pay

Solve for the entry multiple or price that delivers the client's target IRR under the diligence case at the available financing. Return hurdles are the client's, not yours: ask for them and do not assume. Show the headroom between the sponsor-case price and the diligence-case price.

### 7. Value-creation bridge

Decompose equity gain between entry and exit:

- EBITDA growth: (EBITDA at exit - EBITDA at entry) x entry multiple
- Multiple change: (exit multiple - entry multiple) x EBITDA at exit
- Deleveraging and cash generation: net debt at closing - net debt at exit
- Less transaction costs paid at entry

The first two sum to the change in EV. Report each as a share of the total gain. A return that rests mostly on multiple expansion is a red flag; say so.

### 8. Sensitivities

Produce at least:

- IRR and MOIC: entry multiple x exit multiple
- IRR: EBITDA growth x margin
- IRR: leverage x exit year
- Covenant headroom under downside revenue and margin

## Reasonableness checks

- Is total leverage consistent with what lenders accept for this sector and size? Compare with current market terms before relying on any range.
- Does the equity contribution look plausible for the deal type?
- Do cash conversion and interest cover hold in the downside case?
- Does the plan include the capex and NWC needed to deliver its growth?
- Are exit multiple assumptions at or below entry unless a specific reason is documented?
- Does any case breach a covenant, and in which period?

## Common errors to catch

- Debt sized on sell-side or unadjusted EBITDA.
- Fees counted twice, or financing fees expensed instead of capitalized.
- NWC build omitted from a growth case.
- Interest on opening balance combined with a sweep, understating interest, without saying so.
- Minimum cash ignored.
- IRR computed on the wrong dates or ignoring interim flows.
- Returns shown before management dilution.
- Exit multiple applied to a different EBITDA basis than entry (IFRS 16 or pro forma mismatch).
- Tax shield modeled without the interest-limitation rule.
- Revolver sized on average NWC.

## Output format

1. Headline: ability to pay and returns under each case, with the sentence "this works if..." naming the 3-5 assumptions that carry the result.
2. Assumptions table with provenance and evidence grade.
3. Sources and uses.
4. Summary financials, leverage and coverage by period, covenant headroom.
5. Returns table and sensitivity tables.
6. Value-creation bridge.
7. Checks results and open items.

## Handoffs

- Use `financial-due-diligence` for adjusted EBITDA, net debt, NWC target, and capex inputs, and for the financing-capacity view the lender will take.
- Use `commercial-due-diligence` for the revenue case evidence.
- Use `spa-financial-mechanics` when price mechanism choices (locked box, completion accounts, earn-out) change the equity cheque or timing.
