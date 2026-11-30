---
name: commercial-due-diligence
description: Perform commercial due diligence (CDD) on an acquisition target - market definition and sizing, growth drivers, competitive position, customer analysis and reference calls, pricing power, and validation of the revenue plan. Use whenever the user asks whether a target's market is growing, whether a business plan's growth is credible, who the competitors are, how to size a market bottom-up, how to run customer or expert calls, or how to design a customer survey for a deal, even if they never say "commercial due diligence". Produces an evidence-graded commercial case that feeds financial-due-diligence and lbo-modeling. Not for financial statement analysis.
---

# Commercial due diligence

## Purpose

Financial diligence tests the past. The plan depends on the future, and the future depends on the market, the customers, and the competition. This skill tests whether the revenue plan is supported by evidence, and produces a commercial case (usually a haircut to management's growth) that the financial and LBO analysis can use.

## Operating rules

1. **Grade every source.** **S1**: primary evidence (the target's transaction and customer data, customer calls you ran). **S2**: reputable third-party data (regulators, statistics offices, filings, recognized research). **S3**: expert opinion. **S4**: unverified web or press. Headline numbers need two independent sources, at least one S1 or S2. Never state a market figure from memory as fact: search, cite, and give the date and geography.
2. **Protect confidentiality.** Use the project code name in every external search and call. Do not reveal the target, the buyer, or the deal.
3. **Bottom-up beats top-down.** A market built from customers x price x frequency is testable. A top-down percentage of a large number is not. Use top-down only as a cross-check.
4. **Look for disconfirming evidence.** Management selects the customers and the narrative. Deliberately seek lost customers, churned customers, and competitors' success.
5. **Separate market growth from company growth.** State how much of the plan comes from the market, share gain, price, new products, and acquisitions. Each needs its own evidence.
6. **Say what is unsupported.** The honest answer for a plan driver is often "no evidence either way". Report that instead of filling the gap.
7. **Label assumptions and dates.** Market data ages and the post-2020 period distorts many series. Say which years are normal and which are not.

## Workflow

### 1. Hypotheses

List the 3-5 commercial things that must be true for the price to hold (for example: "top customers renew at stable pricing", "the market grows 6% a year", "the product wins against competitor X"). All work serves these. If the investment thesis is unclear, ask for it.

### 2. Market definition and sizing

- Define the market by customer need, geography, and segment. Separate total, serviceable, and obtainable market and never mix them.
- Build bottom-up: number of addressable customers x adoption x average revenue per customer, validated against the target's own data.
- Identify growth drivers and headwinds: demand, regulation, technology, pricing, substitution, cyclicality, customer budget cycles.
- Provide a range and name the assumption that moves it most.

### 3. Competitive position

- Map competitors by segment: scale, positioning, pricing, recent wins and losses.
- Test differentiation: switching costs, integration depth, brand, cost position, regulatory moats.
- Estimate share and share trend. Use win/loss data from the target's CRM where available.
- Identify new-entrant and substitution risk.

### 4. Customer analysis

From the target's data (S1):

- Concentration: top 1, 5, 10, 20 customers, by revenue and by margin.
- Retention: gross and net revenue retention by cohort; churn reasons; contract renewal calendar.
- Price and volume: price increases history and subsequent churn; discounting patterns.
- Cross-sell and expansion evidence.
- Customer lifetime value and acquisition cost for recurring models.

### 5. Customer and expert calls

Design the sample to avoid management-selected bias:

| Segment | Share of sample |
|---|---|
| Top customers | About one third |
| Mid-sized customers | About one third |
| Churned or lost customers, chosen independently of management | At least a quarter |
| Prospects who chose a competitor | As available |

Call guide topics: why they bought, alternatives considered, switching cost, satisfaction by area, pricing acceptance, renewal intent, what would make them leave, competitor perception. Ask open questions first. Record verbatim evidence and how many contacts support each point. Respect expert-network and compliance rules: no confidential or non-public information from the expert's own employer.

For surveys: define the population first, check sample size against the segments you want to split, avoid leading questions, and report response rate and bias risks.

### 6. Pricing and unit economics

- Evidence of pricing power: history of increases, churn after increases, competitor benchmarks.
- Margin by segment, product, and customer.
- For recurring models: CAC payback, LTV/CAC, net retention, sales efficiency. Compute these from the target's data, and verify definitions.

### 7. Plan validation

For each plan driver, assign one of:

- **Supported**: two independent sources, at least one S1 or S2.
- **Partially supported**: some evidence, or only S3.
- **Unsupported**: no evidence or contradicting evidence.

Then build the commercial case: management revenue growth, haircut by driver with the reason, and the resulting revenue and EBITDA effect. Provide an upside and a downside around it.

### 8. Risks

Customer concentration, key-person or key-supplier dependence, regulatory change, technology disruption, channel conflict, and contract terms (change of control, exclusivity, termination rights).

## Pitfalls

- Total addressable market inflated by counting adjacent segments.
- Reference calls chosen by management.
- Survivorship bias: analyzing only customers who stayed.
- Treating a one-off year (a post-crisis rebound, a large single contract) as the growth rate.
- Presenting vendor or analyst forecasts as facts.
- Confusing revenue growth from price with volume growth.
- Ignoring contract terms that make recurring revenue less recurring.

## Output format

1. Commercial conclusion: is the plan supported, partially supported, or unsupported, and the revenue haircut.
2. Market view: size, growth, drivers, with sources and grades.
3. Competitive position.
4. Customer findings, including call and survey evidence with sample sizes.
5. Driver-by-driver plan assessment table: driver | management assumption | evidence | grade | commercial case.
6. Commercial case figures and sensitivities.
7. Risks and open questions.
8. Source list with dates and grades.

## Handoffs

- Give the commercial case to `financial-due-diligence` (Step 6 diligence case) and to `lbo-modeling` as the revenue case.
- Use `data-room-ingestion` outputs for customer, cohort, and pricing analysis from raw files.
