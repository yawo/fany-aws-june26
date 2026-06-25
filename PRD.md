

# Executive summary

Fany is an AI-driven fundamental analysis platform designed to accelerate financial due diligence from weeks to hours for private equity firms, M\&A advisors, and investment banks. The core insight is that the critical gap in the market is not document extraction or valuation modelling , both of which exist in various forms , but the principled, auditable normalization of reported financials into adjusted financials that reflect economic reality rather than accounting presentation.

This document synthesises five strategy sessions conducted to define the business architecture for Fany. It covers the ideal customer profile and beachhead market, team requirements and credibility strategy, prototype data approach and output design, competitive moat construction, revenue model, and build versus partner decisions.

Core thesis: The adjusted financials layer , rules-based, auditable, practitioner-validated , is a gap no current player has solved. The people who feel that pain most acutely bill EUR 500 to 2,000 per hour. That is a business.

## Five-session summary

| Session | Topic | Key decision |
| :---- | :---- | :---- |
| 1 | ICP and beachhead | European mid-market PE, France and Benelux, VP or Principal persona |
| 2 | Team, data strategy and output design | Wirecard as demo case; three-layer output architecture; domain co-founder required |
| 3 | Moat definition | Four-layer moat: data asset, rules knowledge base, workflow lock-in, EU AI Act positioning |
| 4 | Revenue model | Per-deal engagement pricing year one; retainer migration at month 12; portfolio monitoring as recurring base |
| 5 | Build vs partner decisions | Build layers 2, 3, 4; license ingestion and model infrastructure; partner for credibility |

## Business architecture at a glance

| Dimension | Definition |
| :---- | :---- |
| What it is | Rules-based adjusted financials engine for European mid-market PE. Turns reported financials into auditable investment-grade analysis in 24 to 72 hours versus 3 to 6 weeks. |
| Beachhead customer | VP or Principal at European mid-market PE firm. EUR 500M to EUR 3B AUM, France and Benelux. 8 to 15 deals per year with genuine FDD pain. |
| Primary moat | Proprietary adjustment dataset accumulating across every deal processed. Irreplicable without equivalent deal volume. |
| Revenue model | Per-deal engagement year one (EUR 4.5K to EUR 38K depending on target size and depth). Annual retainer with deal credits from year two. Portfolio monitoring at EUR 800 per company per month as recurring base. |
| Exit thesis | Strategic acquisition at year 4 to 5\. Likely acquirers: Datasite, Intralinks, LSEG, Kroll. Acquisition value EUR 15M to EUR 40M depending on ARR and dataset size. |

SESSION 1  |  ICP AND BEACHHEAD MARKET

## Framing principle

ICP is not a demographic. It is a specific human being, in a specific role, at a specific type of firm, with a specific problem they are losing sleep over right now. The beachhead is not the biggest addressable market. It is the segment where a signed contract is achievable within 12 months and a reference customer within 18\.

## Four candidate profiles evaluated

| Profile | Firm type | Pain level | Verdict |
| :---- | :---- | :---- | :---- |
| A | Mid-market PE (EUR 500M to EUR 3B AUM) | High , VP personally runs FDD with 1-2 analysts | SELECTED BEACHHEAD |
| B | M\&A boutique advisory | Medium , one step removed from raw financials | Eliminated , structural constraint |
| C | Big 4 transaction advisory | High , but 18-month procurement cycles | Eliminated , wrong beachhead, potential year-3 partner |
| D | Independent FDD boutiques | Very high , but potential future competitor | Eliminated , do not train your competitors first |

## Selected beachhead: European mid-market PE

One firm type. One use case. One geography. One entry point. Discipline here is more valuable than breadth.

### Beachhead specification

| Firm type | Mid-market PE fund |
| :---- | :---- |
| AUM range | EUR 500M to EUR 3B |
| Deal volume | 8 to 15 deals per year |
| Target persona | VP or Principal running financial due diligence |
| Geography | France and Benelux (primary), broader Europe (year 2\) |
| Entry channel | INSEAD alumni network warm introductions |
| Decision cycle | 3 to 6 months from first meeting to signed contract |
| Budget authority | VP or Principal can approve; no committee required below EUR 50K |

## Rationale for this choice

* INSEAD network provides warm access without cold outreach. Ardian, Eurazeo, PAI, IK Partners, Apax all have INSEAD alumni in VP and Principal roles.

* Mid-market PE firms do not have large internal tech teams and cannot build this themselves. They are buyers, not builders.

* The VP or Principal persona experiences the FDD pain personally, has budget authority for a per-deal engagement, and can champion adoption without committee approval.

* France and Benelux gives geographic focus that matches the founder profile and reduces initial travel and relationship-building overhead.

* Mid-market deal sizes (EUR 50M to EUR 500M revenue targets) produce the accounting complexity that makes Fany useful. Mega-cap public companies do not.

## What you are selling in year one

Give me your data room access on Friday. You have adjusted financials, normalised to IFRS, with full audit notes, by Monday morning.

That is the product for the first 12 months. Layers 2, 3, and 4 of the Fany architecture only. Ingestion can be manual if needed. The valuation models in layer 5 come after two paying customers who trust the adjusted financials output.

SESSION 2  |  DATA STRATEGY, PROTOTYPE AND OUTPUT DESIGN

## Prototype data strategy

The initial instinct to use AAPL, GOOG, and TSLA as prototype data is technically sound but strategically wrong. These companies have pristine Big 4 audited financials, 400 analysts covering them, and zero accounting ambiguity. Running an adjusted financials engine on Apple produces nothing interesting because there is nothing to adjust. The demo looks technically impressive and commercially irrelevant simultaneously.

Your rules engine needs dirty data to prove its value. The CFI framework adjustments light up on a mid-market company with a second-tier auditor and a growth story to tell investors. They do nothing on Apple.

## Recommended prototype dataset

| Priority | Dataset | Purpose |
| :---- | :---- | :---- |
| 1 , Primary | Wirecard AG 2016 to 2018 public filings | Demo and validation case. Known fraud with documented red flags. Every PE partner in Europe knows Wirecard. |
| 2 , Secondary | 3 to 5 US mid-caps with restatements (SEC EDGAR) | Rules engine training on real accounting noise. Search for going concern notes, segment changes, goodwill impairments. |
| 3 , Tertiary | 2 to 3 French or German mid-cap IFRS filers (Euronext) | European PE relevance. Builds IFRS normalisation capability for beachhead market. |
| 4 , Pipeline testing only | AAPL, GOOG, TSLA | Technical pipeline testing. Never in a demo. Never in a client conversation. |

## The Wirecard strategic play

Build the first demo around Wirecard 2017 to 2018 filings. Run the full five-layer Fany stack. Show that the adjusted financials and flags report surfaces the anomalies that human analysts missed or ignored. That is not a technical demo. It is a business case with a EUR 1.9 billion punchline.

Specific signals Fany should detect from public Wirecard filings:

* Related party transaction anomalies in the merchant acquiring segment

* Revenue recognition inconsistencies between reported growth and cash flow generation

* Third-party acquirer balance sheet exposure not adequately disclosed

* Auditor footnote language that deviates from standard confirmatory phrasing

## Output architecture: three layers

PE professionals do not want a report. They want a decision instrument. The difference is not semantic. A report presents information. A decision instrument tells a busy Managing Director in 90 seconds whether this deal deserves more time or gets killed. Everything else is supporting evidence.

### Layer 1: the one page (60 seconds)

Read every time, without exception. Contains:

* Investment signal with visual indicator (Proceed / Proceed with caution / Do not proceed)

* Reported EBITDA versus Adjusted EBITDA with delta percentage and materiality flag

* Quality of earnings rating (High / Medium / Low)

* Valuation range: entry multiple basis, DCF equity value, LBO IRR at proposed entry price

* Top 3 flags with one-line description and estimated financial impact

* Bottom line: a 3-sentence human-readable conclusion written by the system

### Layer 2: the analysis pack (20 to 40 pages)

Five fixed sections consumed by the VP when the signal is interesting:

We will build scenario analysis, documented assumptions, Online web sensitivity simulator using embedded spreadsheet, Excel export, beautiful investment-grade, mcksiney-clarity reports, web audit trails, graph explorations. 

| Section | Content |
| :---- | :---- |
| Quality of earnings bridge | Waterfall chart walking from reported EBITDA to adjusted EBITDA. Each step is a labelled adjustment. This is the single most important visual in the entire output. |
| Adjustment log | Each line item: what was found, why it was adjusted, the CFI rule or accounting standard applied, and a confidence level (High / Medium / Requires Verification). |
| Financial model | DCF and LBO side by side. Three scenarios only: base, upside, downside. Each scenario has one paragraph explaining the single assumption that drives it. |
| Red flags report | Ranked by materiality, not by category. Each flag has estimated financial impact, confidence level, and a recommended verification step for the human analyst. |
| Data room coverage map | Documents analysed, documents missing, documents requested but not received. Defines the perimeter of the analysis. |

### Layer 3: the audit trail (machine-readable)

A structured JSON log of every data point, every source document, every extraction decision, every rule applied, with timestamps and version numbers. Nobody reads this proactively. Its existence is what allows a firm to use Fany on a live deal without existential risk. Every number is defensible back to a source.

The audit trail is also the long-term data asset. After 50 deals it becomes a proprietary dataset of how reported financials were adjusted across sectors, geographies, and deal sizes. Nobody else has that.

## Output format decisions

| Output | Format decision and rationale |
| :---- | :---- |
| Layers 1 and 2 | PDF only. Not a web dashboard. PE professionals share documents over email and in board packs. A dashboard requires login. A PDF travels. |
| Financial model | Excel export mandatory. Every VP will want to pull DCF assumptions into their own model. Providing Excel builds trust faster than any feature. |
| Audit trail | JSON, structured and versioned. Future-proof for EU AI Act compliance requirements. |

## Build sequence for the output layer

| Order | Component | Why this sequence |
| :---- | :---- | :---- |
| 1 | Adjustment log with rationale and confidence levels | This is the engine proof. If this is not right nothing else matters. |
| 2 | EBITDA bridge waterfall | This is the trust builder. Every PE professional understands this format instantly. |
| 3 | One-page deal signal | This is the sales demo. Built on top of a working engine, not before it. |
| 4 | Red flags report | This is the Wirecard demo. High-impact, visually clear, immediately credible. |
| 5 | DCF and LBO model output | Value-add layer added after the adjusted financials engine is validated. |
| 6 | Audit trail JSON | Enterprise unlock. Required for compliance and institutional adoption. |

Critical sequencing principle: do not build the DCF before the adjusted financials engine works cleanly. A DCF on unadjusted numbers is worse than no DCF. It gives false precision on a false foundation.

SESSION 3  |  MOAT DEFINITION

## Opening provocation

Fany currently has no moat. It has a well-designed product with a coherent architecture. That is not the same thing. A well-funded competitor with three senior FDD hires and a GPT-4 wrapper could replicate the five-layer stack in 6 months and the output format in 9\. If the only answer to "what is your moat" is "our technology," you will lose to someone with more money and a bigger sales team.

## What a real moat looks like in B2B financial software

Moats in this category come from exactly four sources. Not technology. Not brand. Not first-mover advantage.

| Moat type | Definition |
| :---- | :---- |
| Data | You have something they cannot buy or scrape |
| Workflow lock-in | Switching costs that are operationally painful |
| Judgment accumulation | The system gets smarter with use in a way that is non-transferable |
| Regulatory positioning | You become the auditable standard |

Fany needs at least two of these. Three is the target. The analysis below assesses each.

## Moat 1: the adjustment dataset

Strength: very high. Timeline to defensibility: 18 to 36 months.

Every time Fany processes a deal, it generates something nobody else has: a structured record of how reported financials were adjusted, why, with what rule, at what confidence level, and what the outcome was.

After 200 deals across sectors and geographies, Fany has a proprietary training dataset for financial adjustment patterns that no competitor can replicate without processing 200 deals. After 500 deals, sector-specific adjustment benchmarks emerge , for example, mid-market SaaS companies in France systematically overstate ARR by 12 to 18 percent through four consistent mechanisms , and these become a sellable intelligence product.

This is the primary moat. But it takes time to accumulate.

Implication: pricing strategy in year one should prioritise deal volume over margin. One anchor client doing 15 to 20 deals per year is worth more strategically than five clients doing 2 deals per year.

## Moat 2: the rules engine as living knowledge base

Strength: medium initially, high if properly constructed. Timeline: 12 months.

The CFI framework is the starting point, not the destination. Every senior analyst who validates or rejects an adjustment feeds signal back into the rules engine. Over time it stops being CFI plus founder judgment and becomes CFI plus practitioner consensus across 50 PE firms.

That is not a rules engine. It is a codified institutional knowledge base for financial due diligence. No competitor builds that from scratch.

This only works if the feedback mechanism is built deliberately from day one. Every output needs a structured feedback pathway where an analyst can mark an adjustment as confirmed, rejected, or modified with a reason.

Implication: version the rules engine publicly with clients. "You are on rules engine v1.4, updated last month based on 23 deal validations." Transparency builds trust and makes the feedback loop feel collaborative rather than extractive.

## Moat 3: workflow lock-in through audit trail

Strength: high once established. Timeline: 6 to 12 months per client.

Once a PE firm runs three deals through Fany and has three structured audit trails in their system, switching to a competitor means losing continuity of methodology. Their IC presentations reference Fany adjustment logic. Their portfolio monitoring uses Fany-normalised financials as the baseline. Their compliance documentation cites Fany audit logs.

The switching cost is not technical. It is institutional. Their internal processes have been built around Fany output format, adjustment terminology, and confidence rating system.

Implication: standardise the output format aggressively and early. One format, one methodology, one terminology. Resist client requests to customise the core structure. Offer customisation only in the presentation layer.

## Moat 4: EU AI Act compliance positioning

Strength: potentially very high. Timeline: 12 to 24 months. Underexplored by all current competitors.

The EU AI Act classifies high-risk AI systems as those used in critical financial decisions. Financial due diligence on PE acquisitions sits squarely in that zone. By 2026 to 2027, PE firms operating in Europe will need to demonstrate that AI tools used in investment decisions are auditable, explainable, and compliant.

Fany architecture , Presidio anonymisation, structured audit trail, confidence levels on every adjustment, versioned rules engine , is already pointing toward compliance by design. Formalising this positioning now and obtaining a legal opinion that Fany meets EU AI Act high-risk system requirements creates the only compliant option in the market at the moment compliance becomes mandatory.

Implication: most competitors are US-based and not thinking about this. Harvey is not thinking about this. Datasite is not thinking about this in the context of financial adjustment AI. Add EU AI Act compliance as an explicit design principle now. It costs almost nothing today and becomes a hard barrier to entry for US competitors in 18 months.

## The complete moat architecture

| Layer | Moat type | Timeline | Mechanism |
| :---- | :---- | :---- | :---- |
| 1 , Data asset | Data | 18 to 36 months | Proprietary adjustment dataset across 200-plus deals. Fine-tuned model via Unsloth on real patterns. |
| 2 , Knowledge base | Judgment accumulation | 12 months | Rules engine versioned with practitioner feedback. Institutional consensus no competitor can buy or scrape. |
| 3 , Switching costs | Workflow lock-in | 6 to 12 months per client | Audit trail continuity, IC format standardisation, portfolio monitoring baseline dependency. |
| 4 , Regulatory | Regulatory positioning | 12 to 24 months | EU AI Act compliant by design. Compliance requirement becomes competitor exclusion for US players. |

## The moat construction go-to-market connection

The adjustment dataset moat requires deal volume. But deal volume requires a working product. The only exit from this bootstrapping loop is the anchor client as co-development partner.

One PE firm, early access, heavily discounted or free for 6 months, in exchange for structured feedback on every deal run through Fany. They get speed and cost savings. You get deal data, practitioner feedback, and a reference customer. This is not a pilot. It is a co-development agreement with commercial terms attached from month 7\.

This is the go-to-market strategy and moat construction strategy simultaneously.

## We offer 2 pricing model

| Model | Description |
| :---- | :---- |
| A: Per deal engagement | Fixed fee per company analysed. Scoped by revenue size of target, document volume, and analysis depth required. |
| B: Annual retainer with deal credits | Annual commitment that buys a defined number of deal analyses. Unused credits roll forward one quarter. |

### 

Model A removes commitment risk for first clients , they pay per deal, no long-term obligation, easy to approve without a procurement process. It forces value-based pricing per engagement. It produces clean data on deal volume per client that informs Model B structure.

SESSION 5  |  BUILD VS PARTNER DECISIONS

## Governing principle

Build only what creates proprietary value. License or partner everything else. Every hour spent building commodity infrastructure is an hour not spent building your moat.

As a solo founder with finite time before needing revenue or funding, every build decision is a time allocation decision. The framework below classifies every Fany component into one of four categories.

| Category | Definition | Action |
| :---- | :---- | :---- |
| 1 , Build and own | Directly constitutes the moat. Cannot be replicated by licensing. Core IP for acquisition value. | Build fully and protect as IP |
| 2 , Build thin on top of licensed | Customisation needed but not ownership. Use existing infrastructure, add a layer. | Use commodity layer, build differentiating logic on top |
| 3 , License and integrate | Commodity infrastructure. Faster and cheaper to buy. No strategic value in building. | License from best-in-class provider |
| 4 , Partner for credibility | You do not need to own it. A partner relationship is more valuable than the capability itself. | Identify and pursue partnership |

## 

## Component-by-component decisions

***IMPORTANT***: 

1. *We dockerize everything with docker compose and host on AWS. but cloud-agnostic.*  
2. *We leverage [https://github.com/bytedance/deer-flow](https://github.com/bytedance/deer-flow) for the AI agent part.*   
3. *We produce only necessary code like highly skilled engineer, not verbose intern.*   
4. *We use the most efficient tools or languages for each part. Python, Go, Rust, Javascript.*  
5. *Well-architected principles: reliable, secure, performant, cost-efficient, ops-excellent*

   

### Layer 1: ingestion and document management

Decision: License and integrate. Category 3\.

Document ingestion, OCR, PDF parsing, and secure storage are solved problems. Time spent on ingestion infrastructure is time stolen from the rules engine. The data room API problem , Datasite, Intralinks, Ansarada , is a year two problem. In year one every document arrives as a PDF or Excel uploaded manually. 

| Component | Recommended tool |
| :---- | :---- |
| Doc extraction and OCR | Docling  |
| Secure document storage | local storage with client-side encryption |
| Data room connectivity | Manual upload in year one |
| Document classification | Fine-tune a small classifier on accumulated data (build thin) |
| Client-facing portal | React front |
| AI Agent management | Use Deerflow harness [https://github.com/bytedance/deer-flow](https://github.com/bytedance/deer-flow). Subagents do NOT have dedicated docker, to keep things simple. |
| GraphRAG | Postgres+pgvectorescale, FalkorDB, BGE3 embedding, cohere  |
| LLMs | Multiple LLMs configurable for each category of task with LLM\_XX\_OPENAI\_BASE\_URL, LLMXX\_OPENAI\_MODEL, LLMXX\_OPENAI\_API\_KEY, |

### Layer 2: extraction and knowledge graph

Decision: Build and own. Category 1\. Core IP.

The way financial entities are linked , a revenue number in the P\&L to the footnote that qualifies it, to the management discussion that contextualises it, to the news article that contradicts it , that graph structure is proprietary. Nobody else has this schema.

Three components to build and own:

* The financial entity schema. FalkorDB node and edge definitions for financial statements, notes, disclosures, management statements, and external signals. This schema evolves with every deal and after 50 deals becomes a genuine asset.

* The IFRS normalisation mapping. A structured mapping layer from reported line items to canonical IFRS names across European accounting conventions. Building this comprehensively is months of work and significant IP.

* The cross-document linker. The component that identifies when a number in the financial statements is qualified, contradicted, or explained by content in another document. This is a LangGraph orchestration problem.

What not to build: a custom embedding model. Use BGE embed and Cohere embed-v3 via openAI compatible API. pgvectorscale handles retrieval. The IP is in the graph structure and linking logic, not the embeddings.

### Layer 3: accounting analysis agents

Decision: Build and own. Category 1\. This is the crown jewel.

The multi-agent accounting analysis layer is the hardest thing to build and the hardest thing to replicate. The agent architecture:

| Agent | Responsibility |
| :---- | :---- |
| Agent harness | Deer-flow orchestrate everything. https://github.com/bytedance/deer-flow |
| Individual Agents  (LangGraph) | Routes documents to specialist agents, manages state across pipeline, handles confidence aggregation |
| Revenue recognition agent | Booking policies, milestone billing, channel stuffing signals, related party revenues |
| Expense normalisation agent | One-off items, D\&A policy, lease capitalisation, R\&D capitalisation vs expensing |
| Working capital agent | DSO/DIO/DPO trends, factoring detection, covenant manipulation signals |
| Balance sheet quality agent | Goodwill impairment signals, asset valuation, off-balance-sheet exposures |
| Management integrity agent | Consistency between narrative and numbers, auditor change signals, related party flags |

### LLM routing strategy. Make everything config with openai-compatible settings

| Task type | Model | Rationale |
| :---- | :---- | :---- |
| Fast structured extraction | Deepseek 4 flash | Low cost, high volume. Cost efficiency at scale. |
| Complex judgment tasks | Deepseek 4 flash | Accounting anomaly detection, narrative vs numbers inconsistency. |
| Highest stakes flags | GLM 5.2 | Used only on critical flags. Slower and expensive but justified. |
| Fine-tuned model (month 18+) | Unsloth fine-tune on adjustment data | Replaces fast extraction tasks. This is the cost moat at scale. |

The Unsloth fine-tune is not a day-one task. It is a month-18 task. Design the training data pipeline now. Every adjustment made manually in years one and two is a training example. Log it with that intention from day one.

### Layer 4: rules engine

Decision: Build and own. Category 1\. Source inputs strategically.

Three input sources for the rules engine:

| Source | Content and value |
| :---- | :---- |
| CFI framework (starting rules) | Publicly available. Structure as versioned rule set. Provides approximately 60 to 80 base rules covering standard adjustments. |
| Academic and regulatory literature | IASB standards, SEC comment letters, ESMA enforcement decisions. SEC comment letters are gold , the regulator telling public companies their accounting is wrong and why. Parse 500 of these for a practitioner-grade rules library. |
| Practitioner feedback loop | Every validation or rejection from anchor clients feeds back into the rules engine. This is the source that compounds. Design the feedback data structure before the first client. |

If required build a DSL with OCaml or equivalent, but analyze.

Layer 5: financial models

Decision: Build thin on top of licensed data. Category 2\.

DCF and LBO models are not differentiated. The differentiation is automatic population from adjusted financials with documented assumptions, not model mechanics. A clean DCF in Python is 200 lines. An LBO is 400 lines.

For market data: license Damodaran public datasets initially for WACC inputs (risk-free rates, equity risk premiums, sector betas). Free and intellectually defensible. Bloomberg or Refinitiv API is a year-two cost.

