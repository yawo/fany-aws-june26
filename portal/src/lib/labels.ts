/** Plain-language labels for every code the engine emits.
 *  Rule: no raw snake_case, rule ids or ULIDs in the UI — codes stay
 *  available in title/tooltip for traceability. */

const titleCase = (v: string) =>
  v.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()).trim();

export const WORKSTREAM_INFO: Record<string, { label: string; checks: string }> = {
  data_room: { label: "Data room", checks: "Are the documents complete, readable and internally consistent?" },
  financial_dd: { label: "Financial due diligence", checks: "Is reported EBITDA clean, and what should be adjusted?" },
  commercial_dd: { label: "Commercial due diligence", checks: "Is growth supported by market and customer evidence?" },
  lbo_review: { label: "Buyout model review", checks: "Does the LBO model start from adjusted, reviewed inputs?" },
  spa_review: { label: "Sale agreement review", checks: "Which findings belong in price, warranties or indemnities?" },
};
export const workstreamLabel = (id: string) => WORKSTREAM_INFO[id]?.label ?? titleCase(id);

const STATUS: Record<string, string> = {
  proposed: "To review", in_review: "In review", accepted: "Accepted",
  disputed: "Disputed", rejected: "Rejected", not_assessed: "Not assessed",
  complete: "Complete", completed: "Completed", partial: "Partly complete",
  blocked: "Blocked — needs documents", skipped: "Not run", pending: "Waiting",
  running: "Running", failed: "Failed", supported: "Supported by evidence",
  conditional: "Conditional", ready: "Ready", present: "Received", missing: "Missing",
  not_applicable: "Not applicable", open: "Open", requested: "Requested from seller",
  in_progress: "In progress", extracted: "Read successfully",
  review_required: "Needs your review", uploaded: "Uploaded",
  classified: "Classified", reconciled: "Reconciled",
  feature_flag_disabled: "Not enabled",
};
export const statusLabel = (v: string | null | undefined) =>
  !v ? "—" : (STATUS[v] ?? titleCase(v));

export const RELIABILITY: Record<string, { label: string; meaning: string }> = {
  high: { label: "High", meaning: "Workbook figures tie out to the annual accounts." },
  medium: { label: "Medium", meaning: "Most figures tie out; some checks could not be completed." },
  low: { label: "Low", meaning: "Figures do not tie out yet — treat conclusions with caution." },
  not_assessed: { label: "Not assessed", meaning: "No workbook was provided to cross-check the accounts." },
};
export const reliabilityLabel = (v: string) => RELIABILITY[v]?.label ?? titleCase(v);
export const reliabilityMeaning = (v: string) => RELIABILITY[v]?.meaning ?? "";

export const READINESS: Record<string, { label: string; meaning: string }> = {
  ready: { label: "Ready", meaning: "All required documents are in." },
  partial: { label: "Partly ready", meaning: "Core documents are in; some items are still outstanding." },
  blocked: { label: "Blocked", meaning: "Required documents are missing — diligence cannot conclude yet." },
  not_assessed: { label: "Not assessed", meaning: "Readiness has not been checked yet." },
};
export const readinessLabel = (v: string) => READINESS[v]?.label ?? titleCase(v);
export const readinessMeaning = (v: string) => READINESS[v]?.meaning ?? "";

const DOC_KIND: Record<string, string> = {
  annual_report: "Annual report", audit_opinion: "Audit opinion",
  interim: "Interim accounts", management_presentation: "Management presentation",
  financial_statements: "Financial statements", tax_return: "Tax return",
  bank_statement: "Bank statement", contract: "Contract", other: "Other document",
};
export const docKindLabel = (v: string | null | undefined) =>
  !v ? "Document" : (DOC_KIND[v] ?? titleCase(v));

export const gradeLabel = (g: string | null | undefined) =>
  ({ A: "Evidence: strong", B: "Evidence: cited", C: "Evidence: indirect", D: "Evidence: uncited" } as Record<string, string>)[g ?? ""] ?? "Evidence: not graded";

export interface CategoryInfo { title: string; checked: string; why: string; next: string }
export const CATEGORY_INFO: Record<string, CategoryInfo> = {
  dso_deterioration: {
    title: "Customers are paying more slowly",
    checked: "We compared receivables days (DSO) across periods in the accounts.",
    why: "Slower collection ties up cash and can signal overdue or doubtful receivables that need provisioning — it affects working capital at closing.",
    next: "Ask for an aged receivables listing and post-closing collections; check the provision against overdue balances.",
  },
  inventory_build: {
    title: "Inventory is building up",
    checked: "We tracked inventory growth against revenue growth.",
    why: "Stock growing faster than sales can hide obsolete items or capitalised costs, flattering EBITDA.",
    next: "Request inventory ageing and obsolescence provisions; confirm finished-goods valuation.",
  },
  factoring: {
    title: "Receivables may be factored",
    checked: "We looked for factoring arrangements in the accounts and notes.",
    why: "Factored receivables can flatter working capital and may reverse after closing.",
    next: "Confirm factoring terms, recourse and the closing-date treatment.",
  },
  channel_stuffing: {
    title: "Possible channel stuffing",
    checked: "We compared revenue, receivables and inventory movements.",
    why: "Shipping ahead of demand inflates revenue that may reverse as returns or credit notes.",
    next: "Review period-end sales, returns and credit notes after closing.",
  },
  goodwill_impairment_risk: {
    title: "Goodwill may be overstated",
    checked: "We reviewed goodwill against documented impairment tests.",
    why: "Untested goodwill can overstate net assets and hide a weak acquisition.",
    next: "Ask for the latest impairment test and its assumptions.",
  },
  off_balance_sheet: {
    title: "Off-balance-sheet commitments",
    checked: "We scanned the notes for guarantees and commitments.",
    why: "Guarantees and commitments are debt-like items for the price bridge.",
    next: "List each commitment and agree its treatment in net debt.",
  },
  reconciliation: {
    title: "Figures do not tie out",
    checked: "We cross-checked the workbook (trial balance / monthly P&L) against the annual accounts, cell by cell.",
    why: "If the workbook and the accounts disagree, adjusted figures built on them cannot be trusted yet.",
    next: "Ask the seller to explain the difference or provide a corrected workbook.",
  },
  revenue_cashflow_divergence: {
    title: "Revenue and cash flow diverge",
    checked: "We compared reported revenue/EBITDA with operating cash generation.",
    why: "Profit without cash often means working-capital absorption or aggressive recognition.",
    next: "Bridge EBITDA to operating cash flow period by period.",
  },
  narrative_numbers_inconsistency: {
    title: "Narrative and numbers disagree",
    checked: "We compared management commentary with the financial statements.",
    why: "Inconsistencies undermine confidence in the rest of the presentation.",
    next: "Put each inconsistency to management and record the answer.",
  },
  lease_capitalisation_inconsistency: {
    title: "Lease treatment is inconsistent",
    checked: "We reviewed lease costs and capitalisation across periods.",
    why: "Inconsistent lease treatment distorts EBITDA comparability and net debt.",
    next: "Confirm lease-by-lease treatment and the debt-like amount.",
  },
  rd_capitalisation_policy: {
    title: "R&D capitalisation policy",
    checked: "We reviewed capitalised development costs and amortisation.",
    why: "Capitalising R&D lifts EBITDA; buyers usually expense it for comparability.",
    next: "Quantify capitalised amounts and propose an EBITDA adjustment.",
  },
  related_party_revenue: {
    title: "Related-party revenue",
    checked: "We looked for revenue from related parties in the accounts.",
    why: "Related-party sales may not be at market terms and may not recur after closing.",
    next: "Confirm pricing, contracts and whether the revenue continues post-closing.",
  },
  related_party: {
    title: "Related-party transactions",
    checked: "We looked for transactions with related parties.",
    why: "Non-market terms distort EBITDA and working capital.",
    next: "Reprice each transaction at market terms and adjust EBITDA.",
  },
  auditor_language_deviation: {
    title: "Auditor wording needs attention",
    checked: "We read the audit opinion for qualifications or emphasis of matter.",
    why: "Unusual auditor language often points at the real risk in the file.",
    next: "Discuss the point with the auditor / seller and document it.",
  },
};
export const categoryInfo = (c: string): CategoryInfo =>
  CATEGORY_INFO[c] ?? {
    title: titleCase(c),
    checked: "We checked this point against the documents provided.",
    why: "It may affect adjusted EBITDA, net debt or working capital.",
    next: "Review the cited source, then accept, dispute or reject this finding.",
  };
export const categoryLabel = (c: string) =>
  CATEGORY_INFO[c] ? CATEGORY_INFO[c].title : c.includes(" ") ? c : titleCase(c);

/** "Flag: dso_deterioration" -> "Customers are paying more slowly";
 *  "Tie-out failed: monthly_to_annual_pl:701000:2024" -> plain sentence. */
export function findingTitle(title: string, category?: string): string {
  const flag = title.match(/^Flag:\s*([a-z_]+)$/i);
  if (flag) return categoryLabel(flag[1]);
  const tie = title.match(/^Tie-out failed:\s*(.+)$/i);
  if (tie) return `Figures do not tie out (${tieOutSubject(tie[1])})`;
  if (/^[a-z][a-z0-9_]*$/.test(title)) return categoryLabel(title);
  return category && CATEGORY_INFO[category] && title.length < 4 ? categoryLabel(category) : title;
}

export function tieOutSubject(checkId: string): string {
  const [kind, account, period] = checkId.split(":");
  const subjects: Record<string, string> = {
    monthly_to_annual_pl: "monthly P&L vs annual accounts",
    monthly_to_annual_bs: "monthly balance sheet vs annual accounts",
    tb_debit_credit: "trial balance debits vs credits",
    stated_total: "stated total vs sum of lines",
  };
  const base = subjects[kind] ?? titleCase(kind);
  return [base, account && !/^\d{4}/.test(account) ? `account ${account}` : "", period ?? ""]
    .filter(Boolean).join(", ");
}

/** Strip engine codes from a message, keeping the substance. */
export function cleanMessage(text: string | null | undefined): string {
  if (!text) return "";
  return text
    .replace(/\b(left|right|difference|tolerance)=/g, (_, k) =>
      ({ left: "Workbook: ", right: "Accounts: ", difference: "Difference: ", tolerance: "Tolerance: " } as Record<string, string>)[k])
    .replace(/\b[a-z]+(?:_[a-z]+){1,}\b/g, (m) =>
      CATEGORY_INFO[m] ? categoryLabel(m).toLowerCase() : m.replace(/_/g, " "))
    .replace(/\s+/g, " ").trim();
}

const AGENTS: Record<string, string> = {
  working_capital: "Working capital review", revenue_quality: "Revenue quality review",
  ebitda_bridge: "EBITDA bridge", net_debt: "Net debt review",
  fast_extract: "Document extraction", judgment: "Analyst review",
  critical_flag: "Red-flag review",
};
export const agentLabel = (v: string | null | undefined) =>
  !v ? "" : (AGENTS[v] ?? titleCase(v.replace(/^cfi\./, "").split(".").pop() ?? v));
