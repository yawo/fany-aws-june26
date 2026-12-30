// Thin fetch wrapper for the Fany BFF (AGENTS_10).
//
// The browser only ever talks to /bff/* on the same origin. The access token
// is stored in sessionStorage (short-lived BFF tokens only, per the PRD) and
// attached as `Authorization: Bearer <token>`. Every helper returns typed JSON
// and throws `BffError` (with status) so React components can branch on 401/403.

const TOKEN_KEY = "fany.bff.token";

export function getAccessToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAccessToken(token: string): void {
  try {
    sessionStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* ignore (private mode) */
  }
}

export function clearAccessToken(): void {
  try {
    sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
}

export class BffError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "BffError";
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = body?.detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    if (resp.status === 401 && path !== "/bff/auth/token" && path !== "/bff/auth/login") {
      clearAccessToken();
      window.location.reload();
    }
    throw new BffError(detail, resp.status);
  }
  if (resp.status === 204) return undefined as T;
  const contentType = resp.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await resp.json()) as T;
  }
  return (await resp.text()) as unknown as T;
}

// ---- types (mirrors of the BFF / upstream contracts) -----------------------

export interface DocumentRef {
  document_ulid?: string;
  ulid?: string;
  deal_id?: string;
  kind?: string;
  effective_kind?: string;
  filename?: string;
  status?: string;
  lifecycle_status?: string;
  classification_confidence?: number | null;
  classification_via?: string | null;
  entity_name?: string | null;
  period?: string | null;
  created_at?: string | null;
}

export interface ExtractionPayload {
  document_ulid?: string;
  markdown?: string;
  text_blocks?: { text?: string; page?: number }[] | string[];
  tables?: unknown[];
  [k: string]: unknown;
}

export function getDocumentExtraction(
  documentUlid: string,
  dealId: string,
): Promise<ExtractionPayload> {
  return request(
    `/bff/documents/${encodeURIComponent(documentUlid)}/extraction?deal_id=${encodeURIComponent(dealId)}`,
  );
}

export interface CoverageMap {
  deal_id: string;
  analysed: { ulid?: string; kind: string; filename?: string; status?: string }[];
  missing: { kind: string }[];
  requested: { kind: string }[];
  not_applicable: { kind: string }[];
  counts: Record<string, number>;
}

export interface ChecklistRow {
  kind: string;
  status: string;
}

export interface GraphNode {
  ulid: string;
  label: string;
  name?: string;
  [k: string]: unknown;
}
export interface GraphEdge {
  from: string;
  to: string;
  type: string;
}
export interface GraphQuery {
  nodes: GraphNode[];
  edges: GraphEdge[];
  count: number;
  total: number;
  depth: number;
  limit: number;
  offset: number;
}

export interface RunSummary {
  run_id: string;
  deal_id: string;
  status: string;
  confidence?: number;
  started_at: string;
  finished_at?: string;
}

export interface SimulatorKnob {
  key: string;
  label: string;
  unit?: string;
  default: number;
  min: number;
  max: number;
  step: number;
  source: string;
}
export interface SimulatorSpec {
  deal_id: string;
  model: string;
  recompute_endpoint: string;
  knobs: SimulatorKnob[];
  output_keys: string[];
  template_version: string;
}

export interface FlagRow {
  ulid?: string;
  event?: string;
  category?: string;
  materiality?: string;
  confidence?: number;
  rule_id?: string;
  deal_id?: string;
  ts?: string;
  extra?: Record<string, unknown>;
}

export interface AuditEvent {
  ulid: string;
  event: string;
  actor: string;
  ts: string;
  deal_id?: string;
  confidence?: number;
  source_refs?: string[];
}

export interface ProvenanceNode {
  ulid: string;
  kind: string;
  label?: string;
  page?: number;
  quote?: string;
  source_refs?: string[];
  via: string;
}
export interface ProvenanceTrace {
  entity_ulid: string;
  deal_id?: string;
  chain: ProvenanceNode[];
  source_documents: ProvenanceNode[];
  audit_events: Record<string, unknown>[];
}

export interface OutputBundle {
  deal_id: string;
  one_page_pdf_url: string;
  analysis_pack_pdf_url: string;
  audit_json_url: string;
  excel_url?: string;
  generated_at: string;
  template_version: string;
}

// ---- API surface -----------------------------------------------------------

export async function login(
  email: string,
  password: string,
): Promise<string> {
  const resp = await request<{ access_token: string }>(
    "/bff/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
  );
  setAccessToken(resp.access_token);
  return resp.access_token;
}

export function whoami(): Promise<{
  user_id: string;
  client_id: string;
  deal_ids: string[] | null;
  org_id: string;
  role: string;
}> {
  return request("/bff/auth/whoami");
}

export function listDocuments(dealId: string): Promise<{
  documents: DocumentRef[];
}> {
  return request(`/bff/documents?deal_id=${encodeURIComponent(dealId)}`);
}

export function uploadDocument(
  dealId: string | null,
  file: File,
  clientId: string,
  onProgress?: (pct: number) => void,
): Promise<DocumentRef> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/bff/documents");
    const token = getAccessToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    if (dealId) xhr.setRequestHeader("X-Deal-Id", dealId);
    xhr.setRequestHeader("X-Client-Id", clientId);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as DocumentRef);
        } catch (err) {
          reject(new BffError("invalid JSON response", xhr.status));
        }
      } else {
        reject(new BffError(xhr.statusText || "upload failed", xhr.status));
      }
    };
    xhr.onerror = () => reject(new BffError("network error", 0));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

export function setChecklist(
  dealId: string,
  types: string[],
): Promise<{ deal_id: string; checklist: ChecklistRow[] }> {
  return request(`/bff/documents/${encodeURIComponent(dealId)}/checklist`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ types }),
  });
}

export function patchChecklist(
  dealId: string,
  kind: string,
  status: string,
): Promise<{ deal_id: string; kind: string; status: string }> {
  return request(
    `/bff/documents/${encodeURIComponent(dealId)}/checklist/${encodeURIComponent(kind)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    },
  );
}

export function getCoverage(dealId: string): Promise<CoverageMap> {
  return request(`/bff/documents/${encodeURIComponent(dealId)}/coverage`);
}

export function queryGraph(params: {
  dealId?: string;
  nodeType?: string;
  depth?: number;
  limit?: number;
  offset?: number;
}): Promise<GraphQuery> {
  const qs = new URLSearchParams();
  if (params.dealId) qs.set("deal_id", params.dealId);
  if (params.nodeType) qs.set("node_type", params.nodeType);
  if (params.depth !== undefined) qs.set("depth", String(params.depth));
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  return request(`/bff/graph?${qs.toString()}`);
}

export function startRun(dealId: string): Promise<RunSummary> {
  return request(
    `/bff/agents/run?deal_id=${encodeURIComponent(dealId)}`,
    { method: "POST" },
  );
}

export function getRun(runId: string): Promise<RunSummary> {
  return request(`/bff/agents/runs/${encodeURIComponent(runId)}`);
}

export function listRuns(): Promise<{ runs: RunSummary[]; count: number }> {
  return request(`/bff/agents/runs`);
}

// ---- diligence (DD M3–M5 contracts, fany_config.diligence) ----------------

export type WorkstreamId =
  | "data_room"
  | "financial_dd"
  | "commercial_dd"
  | "lbo_review"
  | "spa_review";

export interface DiligenceSourceRef {
  id: string;
  kind: "document" | "external" | "assumption" | "system";
  label?: string | null;
  document_id?: string | null;
  page?: number | null;
  sheet?: string | null;
  cell_range?: string | null;
  external_url?: string | null;
  external_title?: string | null;
}

export interface DiligenceFinding {
  id: string;
  workstream: WorkstreamId;
  category: string;
  title: string;
  description?: string;
  period?: string | null;
  entity?: string | null;
  amount?: number | null;
  amount_low?: number | null;
  amount_high?: number | null;
  currency?: string | null;
  support_grade?: "A" | "B" | "C" | "D" | null;
  cdd_grade?: string | null;
  confidence: number;
  status: string;
  is_material?: boolean | null;
  rationale?: string;
  source_refs: DiligenceSourceRef[];
  reviewer?: string | null;
  reviewer_note?: string | null;
  reviewed_at?: string | null;
}

export interface DiligenceStage {
  stage_id: string;
  workstream: WorkstreamId;
  status: string;
  reason?: string | null;
  evidence_count?: number;
  result_count?: number;
}

export interface DiligenceOpenItem {
  id: string;
  title: string;
  why_it_matters?: string;
  owner?: string | null;
  status: string;
  blocking_workstreams: WorkstreamId[];
  related_finding_ids?: string[];
}

/** DD M6 data-room readiness (GET /bff/documents/{deal_id}/readiness). */
export interface ReadinessGroup {
  group: string;
  status: "present" | "missing" | "not_applicable" | string;
  checklist_status?: string | null;
  document_ulids?: string[];
  period_required?: boolean;
}

export interface DataRoomReadiness {
  readiness: "ready" | "partial" | "blocked" | string;
  template?: string;
  periods?: string[];
  groups?: ReadinessGroup[];
  missing_periods?: { group: string; period: string; reason: string }[];
  unknown_classifications?: unknown[];
  lifecycle_counts?: Record<string, number>;
  counts?: Record<string, number>;
}

export function getDataRoomReadiness(
  dealId: string,
): Promise<DataRoomReadiness> {
  return request(
    `/bff/documents/${encodeURIComponent(dealId)}/readiness`,
  );
}

export interface DiligenceResult {
  selected_workstreams: WorkstreamId[];
  stages: DiligenceStage[];
  findings: DiligenceFinding[];
  open_items: DiligenceOpenItem[];
  conclusion_status: string;
  ingestion_assessment?: { readiness?: string; [k: string]: unknown } | null;
  reconciliation_assessment?: { reliability?: string; [k: string]: unknown } | null;
  commercial_case?: { status?: string; [k: string]: unknown } | null;
  model_assessment?: {
    status?: string;
    reliability_gate?: string;
    [k: string]: unknown;
  } | null;
  spa_assessment?: { status?: string; [k: string]: unknown } | null;
  generated_at?: string;
}

export interface DiligenceResponse {
  deal_id: string;
  run_id: string;
  diligence_result: DiligenceResult;
}

export function getDiligence(
  dealId: string,
  runId: string,
): Promise<DiligenceResponse> {
  return request(
    `/bff/deals/${encodeURIComponent(dealId)}/runs/${encodeURIComponent(runId)}/diligence`,
  );
}

export interface FindingReviewOutcome {
  deal_id: string;
  run_id: string;
  finding: DiligenceFinding;
  previous_status?: string;
  changed: boolean;
}

export function reviewFinding(
  dealId: string,
  runId: string,
  findingId: string,
  body: { status: string; reviewer_note?: string },
): Promise<FindingReviewOutcome> {
  return request(
    `/bff/deals/${encodeURIComponent(dealId)}/runs/${encodeURIComponent(runId)}/diligence/findings/${encodeURIComponent(findingId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function runDcf(dealId: string): Promise<Record<string, unknown>> {
  return request(`/bff/models/dcf?deal_id=${encodeURIComponent(dealId)}`, {
    method: "POST",
  });
}

export function simulatorSpec(
  dealId: string,
  model = "dcf",
): Promise<SimulatorSpec> {
  return request(
    `/bff/output/${encodeURIComponent(dealId)}/simulator?model=${model}`,
  );
}

export function buildPack(dealId: string): Promise<OutputBundle> {
  return request(`/bff/output/pack?deal_id=${encodeURIComponent(dealId)}`, {
    method: "POST",
  });
}

export function flags(dealId: string): Promise<{ deal_id: string; flags: FlagRow[] }> {
  return request(`/bff/flags?deal_id=${encodeURIComponent(dealId)}`);
}

/** Why an output was rejected (REVIEW_OPUS_OCT H3). Required with decision=rejected. */
export type RejectionReason = "extraction_error" | "judgment_disagreement";

export function submitFeedback(body: {
  target_ulid: string;
  decision: "confirmed" | "rejected" | "modified";
  rejection_reason?: RejectionReason;
  reason: string;
  analyst_id: string;
  deal_id?: string;
  rule_id?: string;
  rule_version?: string;
  modified_payload?: Record<string, unknown>;
}): Promise<Record<string, unknown>> {
  return request("/bff/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function listAuditEvents(
  dealId: string,
  opts: { since?: string; eventType?: string; limit?: number; offset?: number } = {},
): Promise<{ deal_id: string; count: number; events: AuditEvent[] }> {
  const qs = new URLSearchParams({ deal_id: dealId });
  if (opts.since) qs.set("since", opts.since);
  if (opts.eventType) qs.set("event_type", opts.eventType);
  if (opts.limit !== undefined) qs.set("limit", String(opts.limit));
  if (opts.offset !== undefined) qs.set("offset", String(opts.offset));
  return request(`/bff/audit/events?${qs.toString()}`);
}

export function traceProvenance(
  entityUlid: string,
  dealId?: string,
): Promise<ProvenanceTrace> {
  const qs = new URLSearchParams();
  if (dealId) qs.set("deal_id", dealId);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request(`/bff/audit/trace/${encodeURIComponent(entityUlid)}${suffix}`);
}

// ---- Dashboard (AGENTS_12) ------------------------------------------------

export interface DashboardSummary {
  principal_id: string;
  deals_total: number;
  active: number;
  completed: number;
  credits_used: number;
  credits_remaining: number;
  license_tier: string;
  generated_at: string;
  degraded: string[];
}

export interface PipelineCard {
  deal_id: string;
  client_id: string;
  company: string;
  last_activity: string | null;
  ebitda_delta_pct: number | null;
  latest_run_id: string | null;
  latest_signal: string | null;
}

export interface PipelineColumn {
  status: string;
  deals: PipelineCard[];
}

export interface DashboardPipeline {
  principal_id: string;
  columns: PipelineColumn[];
  generated_at: string;
  degraded: string[];
}

export interface RecentAnalysis {
  deal_id: string;
  client_id: string;
  company: string;
  run_id: string;
  finished_at: string | null;
  signal: string | null;
  confidence: number | null;
  one_page_pdf_url: string | null;
}

export interface DashboardRecent {
  principal_id: string;
  analyses: RecentAnalysis[];
  generated_at: string;
  degraded: string[];
}

export interface DashboardUsage {
  principal_id: string;
  license_tier: string;
  deals_this_quarter: number;
  deals_included: number;
  overage_deals: number;
  credits_used: number;
  credits_remaining: number;
  generated_at: string;
  degraded: string[];
}

// The portal's "current deal" context (DealSwitcher, deal-context bar, deal-scoped
// nav) — a trimmed-down view built from PipelineCard/RecentAnalysis rows, not its
// own BFF resource.
export interface ActiveDeal {
  deal_id: string;
  company: string;
  status: string;
  ebitda_delta_pct?: number | null;
}

export function dashboardSummary(): Promise<DashboardSummary> {
  return request("/bff/dashboard/summary");
}

export function dashboardPipeline(teamId: string | null = null): Promise<DashboardPipeline> {
  const qs = teamId ? `?team_id=${encodeURIComponent(teamId)}` : "";
  return request(`/bff/dashboard/pipeline${qs}`);
}

export function dashboardRecent(limit = 10): Promise<DashboardRecent> {
  const qs = new URLSearchParams({ limit: String(limit) });
  return request(`/bff/dashboard/recent-analyses?${qs.toString()}`);
}

export function dashboardUsage(): Promise<DashboardUsage> {
  return request("/bff/dashboard/usage");
}

// ---- Portfolio monitoring (AGENTS_27) -------------------------------------

export interface PortfolioDriftFlag {
  kind: string;
  identity: string;
  rationale: string;
  quarters: number;
  periods: string[];
  materiality: string;
}

export interface PortfolioSparklinePoint {
  period: string;
  adjusted_ebitda: number;
}

export interface PortfolioCompany {
  id: string;
  fund_id: string;
  name: string;
  currency: string;
  status: string;
  sparkline: PortfolioSparklinePoint[];
  drift_flags: PortfolioDriftFlag[];
  latest_delta: { summary?: string; [k: string]: unknown } | null;
}

export interface PortfolioGrid {
  fund_id: string;
  companies: PortfolioCompany[];
}

export interface PortfolioBilling {
  fund_id: string;
  active_companies: number;
  /** Companies with at least one engine-derived snapshot (the only ones billed). */
  billable_companies?: number;
  company_months: number;
  charge_cents: number;
}

export interface RulesChangelog {
  release_version: string | null;
  total_validations: number;
  your_validations: number;
  engine_updates: number;
  entries: { rule_id: string; decision: string; new_rule_version: string | null; ts: string; yours: boolean }[];
}

export function rulesChangelog(): Promise<RulesChangelog> {
  return request("/bff/rules/changelog");
}

export function portfolioCompanies(): Promise<PortfolioGrid> {
  return request("/bff/portfolio");
}

export function portfolioBilling(): Promise<PortfolioBilling> {
  return request("/bff/portfolio/billing");
}

export function registerPortfolioCompany(
  name: string,
  status = "active",
): Promise<PortfolioCompany> {
  return request("/bff/portfolio/companies", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, status }),
  });
}

// One home for the browser save-as dance (a Firefox/anchor fix lands once).
function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

// Fetch a binary body (PDF) through the BFF with auth, then save it as a file.
async function downloadFile(path: string, filename: string, init: RequestInit = {}): Promise<void> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    if (resp.status === 401) {
      clearAccessToken();
      window.location.reload();
    }
    let detail = resp.statusText;
    try {
      detail = (await resp.json())?.detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new BffError(detail, resp.status);
  }
  saveBlob(await resp.blob(), filename);
}

/** AGENTS_31: download the ranked document request list as a copyable text file. */
export async function downloadRequestList(dealId: string): Promise<void> {
  const body = await request<{ text: string }>(
    `/bff/documents/${encodeURIComponent(dealId)}/request-list`,
  );
  saveBlob(new Blob([body.text], { type: "text/plain" }), `fany_${dealId}_request_list.txt`);
}

/** AGENTS_31: download the request list as a letterhead PDF (for the seller's advisor). */
export function downloadRequestListPdf(dealId: string, language = "en"): Promise<void> {
  return downloadFile(
    `/bff/documents/${encodeURIComponent(dealId)}/request-list.pdf?language=${encodeURIComponent(language)}`,
    `fany_${dealId}_request_list.pdf`,
  );
}

/** AGENTS_27 / REVIEW_OPUS_OCT H1: record a quarterly monitoring snapshot.
 * Engine path: pass the completed run of the quarter's filing (`runId`); the
 * BFF reads its AdjustedFinancials server-side. Manual path: numbers only,
 * stored as "unverified" and never billed. The browser never sends a payload. */
export function uploadSnapshot(
  companyId: string,
  period: string,
  source: { runId: string } | { ebitda: number; revenue?: number },
): Promise<{ period: string }> {
  const body =
    "runId" in source
      ? { period, run_id: source.runId }
      : { period, ebitda: source.ebitda, ...(source.revenue !== undefined ? { revenue: source.revenue } : {}) };
  return request(`/bff/portfolio/companies/${encodeURIComponent(companyId)}/snapshot`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** AGENTS_27: download the quarterly delta-memo PDF (two most recent snapshots). */
export function downloadDeltaMemo(companyId: string): Promise<void> {
  return downloadFile(
    `/bff/portfolio/companies/${encodeURIComponent(companyId)}/delta-memo.pdf`,
    `fany_${companyId}_delta_memo.pdf`,
  );
}

/** AGENTS_30: download the per-deal EU AI Act disclosure annex PDF. */
export function downloadDisclosureAnnex(dealId: string): Promise<void> {
  return downloadFile(
    `/bff/deals/${encodeURIComponent(dealId)}/disclosure-annex`,
    `fany_${dealId}_disclosure_annex.pdf`,
    { method: "POST" },
  );
}

/** AGENTS_30: download the org-wide vendor security pack PDF. */
export function downloadVendorSecurityPack(): Promise<void> {
  return downloadFile(
    "/bff/compliance/vendor-security-pack.pdf",
    "fany_vendor_security_pack.pdf",
  );
}

/** AGENTS_30: offboard a deal — purge raw documents, keep audit + benchmark. */
export function offboardDeal(dealId: string): Promise<Record<string, unknown>> {
  return request(`/bff/deals/${encodeURIComponent(dealId)}/offboard`, { method: "POST" });
}

// ---- Settings (AGENTS_13) -------------------------------------------------

export type FlagThreshold = "low" | "medium" | "high";
export type AnalysisDepth = "standard" | "deep" | "comprehensive";
export type Currency = "EUR" | "USD" | "GBP";
export type ConfidenceThreshold = "low" | "medium" | "high";
export type PdfLayout = "compact" | "full";
export type ExcelTemplate = "standard" | "custom";
export type Theme = "light" | "dark" | "system";
export type DateFormat = "DD/MM/YYYY" | "MM/DD/YYYY";
export type NumberFormat = "european" | "us";

export interface Notifications {
  email_on_complete: boolean;
  email_on_flag: boolean;
  flag_threshold: FlagThreshold;
  weekly_digest: boolean;
  deal_status_change: boolean;
}

export interface AnalysisDefaults {
  depth: AnalysisDepth;
  currency: Currency;
  confidence_threshold: ConfidenceThreshold;
  auto_excel: boolean;
  include_management_agent: boolean;
}

export interface ExportFormats {
  pdf_layout: PdfLayout;
  excel_template: ExcelTemplate;
  include_audit_json: boolean;
}

export interface Appearance {
  theme: Theme;
  date_format: DateFormat;
  number_format: NumberFormat;
}

export interface Preferences {
  notifications: Notifications;
  analysis_defaults: AnalysisDefaults;
  export_formats: ExportFormats;
  appearance: Appearance;
}

export function getSettings(): Promise<Preferences> {
  return request("/bff/settings");
}

export function updateNotifications(body: Notifications): Promise<{ success: boolean }> {
  return request("/bff/settings/notifications", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function updateAnalysis(body: AnalysisDefaults): Promise<{ success: boolean }> {
  return request("/bff/settings/analysis", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function updateExports(body: ExportFormats): Promise<{ success: boolean }> {
  return request("/bff/settings/exports", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function updateAppearance(body: Appearance): Promise<{ success: boolean }> {
  return request("/bff/settings/appearance", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ---- Appearance helpers (AGENTS_13 §3.2) ----------------------------------

export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  root.classList.remove("theme-light", "theme-dark");
  if (theme === "system") {
    const prefersDark =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.classList.add(prefersDark ? "theme-dark" : "theme-light");
    root.dataset.theme = prefersDark ? "dark" : "light";
    return;
  }
  root.classList.add(theme === "dark" ? "theme-dark" : "theme-light");
  root.dataset.theme = theme;
}

export function formatDate(
  iso: string | null | undefined,
  fmt: DateFormat,
): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  const yyyy = d.getUTCFullYear();
  return fmt === "MM/DD/YYYY" ? `${mm}/${dd}/${yyyy}` : `${dd}/${mm}/${yyyy}`;
}

export function formatNumber(
  n: number | null | undefined,
  fmt: NumberFormat,
): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const locale = fmt === "us" ? "en-US" : "de-DE";
  return new Intl.NumberFormat(locale).format(n);
}

// ---- Admin (AGENTS_14) -----------------------------------------------------

export interface AdminUser {
  id: string;
  email: string;
  name: string | null;
  role: "analyst" | "admin";
  organization_id: string | null;
  organization_name: string | null;
  status: "active" | "inactive" | "pending";
  last_login_at: string | null;
  created_at: string;
  auth_provider: "email" | "google" | "sso";
}

export interface AdminUserList {
  users: AdminUser[];
  total: number;
  page: number;
  limit: number;
}

export interface AdminOrganization {
  id: string;
  name: string;
  license_tier: "starter" | "professional" | "enterprise";
  deal_credits_remaining: number;
  deal_count: number;
  user_count: number;
  created_at: string;
}

export interface AdminOrganizationList {
  organizations: AdminOrganization[];
  total: number;
}

export interface AdminLicenseTierFeatures {
  portfolio_monitoring: boolean;
  dcf_model: boolean;
  lbo_model: boolean;
  sso: boolean;
  max_users: number;
  [k: string]: unknown;
}

export interface AdminLicenseTier {
  id: string;
  name: "starter" | "professional" | "enterprise";
  monthly_price_cents: number;
  included_deals: number;
  overage_price_cents: number;
  features: AdminLicenseTierFeatures;
}

export interface AdminLicenseTiers {
  tiers: AdminLicenseTier[];
}

export interface AdminFeatureFlag {
  id: string;
  name: string;
  description: string | null;
  enabled_globally: boolean;
  rollout_percentage: number;
  override_count: number;
}

export interface AdminFeatureList {
  features: AdminFeatureFlag[];
}

export interface AdminAuditLog {
  id: string;
  user_id: string | null;
  user_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface AdminAuditLogList {
  logs: AdminAuditLog[];
  total: number;
}

export interface AdminServiceHealth {
  name: string;
  status: "healthy" | "degraded" | "down";
  last_check: string;
  latency_ms: number;
}

export interface AdminSystemStatus {
  services: AdminServiceHealth[];
  overall: "healthy" | "degraded" | "down";
}

export interface AdminMaintenanceState {
  enabled: boolean;
  message: string;
  estimated_duration_minutes: number;
  updated_at: string;
}

export interface AdminLLMProvider {
  name: string;
  category: string;
  status: "healthy" | "degraded" | "down";
  last_success: string | null;
  error_rate_pct: number;
}

export interface AdminLLMProviders {
  providers: AdminLLMProvider[];
}

export function adminUsers(
  page = 1,
  limit = 50,
): Promise<AdminUserList> {
  const qs = new URLSearchParams({ page: String(page), limit: String(limit) });
  return request(`/bff/admin/users?${qs.toString()}`);
}

export function adminInviteUser(body: {
  email: string;
  name: string;
  role: "analyst" | "admin";
  organization_id: string;
}): Promise<{ id: string; invite_sent: boolean; invite_expires_at: string }> {
  return request("/bff/admin/users/invite", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminUpdateUserRole(
  userId: string,
  role: "analyst" | "admin",
): Promise<{ success: boolean }> {
  return request(`/bff/admin/users/${encodeURIComponent(userId)}/role`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
  });
}

export function adminUpdateUserStatus(
  userId: string,
  status: "active" | "inactive",
): Promise<{ success: boolean }> {
  return request(`/bff/admin/users/${encodeURIComponent(userId)}/status`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

export function adminBulkDeactivate(
  userIds: string[],
): Promise<{ deactivated_count: number }> {
  return request("/bff/admin/users/bulk-deactivate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_ids: userIds }),
  });
}

export function adminOrganizations(
  page = 1,
  limit = 50,
  tier?: "starter" | "professional" | "enterprise",
): Promise<AdminOrganizationList> {
  const qs = new URLSearchParams({ page: String(page), limit: String(limit) });
  if (tier) qs.set("tier", tier);
  return request(`/bff/admin/organizations?${qs.toString()}`);
}

export function adminCreateOrganization(body: {
  name: string;
  license_tier: "starter" | "professional" | "enterprise";
  initial_credits: number;
}): Promise<{ id: string }> {
  return request("/bff/admin/organizations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminAdjustCredits(
  orgId: string,
  body: {
    operation: "set" | "add" | "subtract";
    amount: number;
    reason: string;
  },
): Promise<{ previous_credits: number; new_credits: number }> {
  return request(
    `/bff/admin/organizations/${encodeURIComponent(orgId)}/credits`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function adminUpdateOrgTier(
  orgId: string,
  tier: "starter" | "professional" | "enterprise",
): Promise<{ success: boolean }> {
  return request(`/bff/admin/organizations/${encodeURIComponent(orgId)}/tier`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tier }),
  });
}

export function adminLicenseTiers(): Promise<AdminLicenseTiers> {
  return request("/bff/admin/licenses/tiers");
}

export function adminFeatures(): Promise<AdminFeatureList> {
  return request("/bff/admin/features");
}

export function adminUpdateFeature(
  featureId: string,
  body: { enabled_globally: boolean; rollout_percentage: number },
): Promise<{ success: boolean }> {
  return request(`/bff/admin/features/${encodeURIComponent(featureId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminSetFeatureOverride(
  featureId: string,
  orgId: string,
  enabled: boolean,
): Promise<{ success: boolean }> {
  return request(
    `/bff/admin/features/${encodeURIComponent(featureId)}/orgs/${encodeURIComponent(orgId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    },
  );
}

export function adminAuditLogs(params: {
  page?: number;
  limit?: number;
  user_id?: string;
  action?: string;
  resource_type?: string;
  from?: string;
  to?: string;
} = {}): Promise<AdminAuditLogList> {
  const qs = new URLSearchParams();
  qs.set("page", String(params.page ?? 1));
  qs.set("limit", String(params.limit ?? 100));
  if (params.user_id) qs.set("user_id", params.user_id);
  if (params.action) qs.set("action", params.action);
  if (params.resource_type) qs.set("resource_type", params.resource_type);
  if (params.from) qs.set("from", params.from);
  if (params.to) qs.set("to", params.to);
  return request(`/bff/admin/audit-logs?${qs.toString()}`);
}

export function adminSystemStatus(): Promise<AdminSystemStatus> {
  return request("/bff/admin/system/status");
}

export function adminGetMaintenance(): Promise<AdminMaintenanceState> {
  return request("/bff/admin/system/maintenance");
}

export function adminSetMaintenance(body: {
  enabled: boolean;
  message: string;
  estimated_duration_minutes: number;
}): Promise<AdminMaintenanceState> {
  return request("/bff/admin/system/maintenance", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminLLMProviders(): Promise<AdminLLMProviders> {
  return request("/bff/admin/system/llm-providers");
}

export interface AdminConversionStat {
  screened: number;
  converted: number;
  conversion_rate: number;
}

export interface AdminCorpusStat {
  total_observations: number;
  buckets: number;
  by_source: Record<string, number>;
}

export interface UnitEconomicsProduct {
  runs: number;
  mean_cost_eur_cents: number;
  total_cost_eur_cents: number;
  price_eur_cents: number | null;
  gross_margin_pct: number | null;
}

export interface AdminEconomicsStat {
  products: Record<string, UnitEconomicsProduct>;
  cost_by_run_eur_cents: Record<string, number>;
  spend_by_org_eur_cents: Record<string, number>;
  reference_full_price_eur_cents: number;
}

export interface AdminUsageStat {
  deals: number;
  runs: number;
  screening_runs: number;
  full_runs: number;
  runs_this_quarter: number;
  runs_prev_quarter: number;
  qoq_delta: number;
}

export interface AdminMetrics {
  conversion: AdminConversionStat | null;
  corpus: AdminCorpusStat | null;
  economics: AdminEconomicsStat | null;
  usage: AdminUsageStat | null;
}

export function adminMetrics(): Promise<AdminMetrics> {
  return request("/bff/admin/metrics");
}

export interface AdminQuote {
  revenue_band: string;
  doc_count: number;
  depth: string;
  quote_cents: number;
}

export function adminQuote(
  revenueBand: string,
  docCount: number,
  depth: string,
): Promise<AdminQuote> {
  const params = new URLSearchParams({
    revenue_band: revenueBand,
    doc_count: String(docCount),
    depth,
  });
  return request(`/bff/admin/quote?${params.toString()}`);
}

// ---- Billing (AGENTS_16) ---------------------------------------------------

export type Tier = "starter" | "professional" | "enterprise";
export type SubscriptionStatus =
  | "active"
  | "past_due"
  | "canceled"
  | "trialing"
  | "incomplete";

export interface Subscription {
  tier: Tier;
  status: SubscriptionStatus;
  current_period_start: string | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  deals_used: number;
  deals_included: number;
}

export interface CheckoutResponse {
  checkout_url: string;
  session_id?: string;
}

export interface PortalSession {
  portal_url: string;
}

export interface Invoice {
  id: string;
  billing_account_id: string;
  stripe_invoice_id: string;
  amount_cents: number;
  currency: string;
  status: string;
  invoice_pdf_url: string | null;
  invoice_date: string;
  created_at: string;
}

export interface BillingHistory {
  invoices: Invoice[];
}

export interface AdminBillingAccount {
  id: string;
  organization_id: string;
  organization_name: string | null;
  stripe_customer_id: string;
  tier: Tier;
  subscription_status: string;
  total_revenue_cents: number;
}

export interface AdminBillingAccounts {
  accounts: AdminBillingAccount[];
  total: number;
}

export function getSubscription(): Promise<Subscription> {
  return request("/bff/billing/subscription");
}

export function createCheckout(body: {
  tier: Tier;
  success_url?: string;
  cancel_url?: string;
}): Promise<CheckoutResponse> {
  return request("/bff/billing/checkout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function createPortalSession(): Promise<PortalSession> {
  return request("/bff/billing/portal", { method: "POST" });
}

export function listInvoices(): Promise<BillingHistory> {
  return request("/bff/billing/history");
}

export function adminBillingAccounts(params: {
  page?: number;
  limit?: number;
  tier?: Tier;
} = {}): Promise<AdminBillingAccounts> {
  const qs = new URLSearchParams({ page: String(params.page ?? 1), limit: String(params.limit ?? 50) });
  if (params.tier) qs.set("tier", params.tier);
  return request(`/bff/admin/billing/accounts?${qs.toString()}`);
}

export function adminUpdateBillingTier(
  tierName: string,
  body: {
    monthly_price_cents: number;
    included_deals: number;
    overage_price_cents: number;
    features: Record<string, unknown>;
    stripe_price_id?: string;
  },
): Promise<{ success: boolean }> {
  return request(`/bff/admin/billing/tiers/${encodeURIComponent(tierName)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminRefund(body: {
  billing_account_id: string;
  invoice_id: string;
  amount_cents: number;
  reason: string;
}): Promise<{ refund_id: string; status: string }> {
  return request("/bff/admin/billing/refund", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}


// --- Admin SSO (AGENTS_16 §2.5) -------------------------------------------
// The auth service owns SSO configuration (it is the IdP). The SPA calls
// /admin/sso directly on the auth service origin (the Vite dev proxy mounts
// /auth + /admin so the browser shares one origin in development); production
// routes these through /bff/admin/sso/* (the documented upgrade path).

export interface SsoConfiguration {
  id: string;
  organization_id: string;
  provider_type: "saml" | "oidc";
  name: string;
  attribute_mapping: { email: string; name: string; groups: string };
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface SsoConfigPayload {
  // SAML
  entry_point?: string;
  certificate?: string;
  issuer?: string;
  // OIDC
  discovery_url?: string;
  client_id?: string;
  client_secret?: string;
}

export interface AdminSsoList {
  configurations: SsoConfiguration[];
}

const AUTH_ADMIN_BASE = (import.meta as unknown as { env?: Record<string, string> }).env
  ?.VITE_AUTH_BASE_URL;

function authAdminUrl(path: string): string {
  if (AUTH_ADMIN_BASE) return AUTH_ADMIN_BASE.replace(/\/$/, "") + path;
  return path;
}

async function authAdminRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(authAdminUrl(path), { ...init, headers });
  if (!resp.ok) {
    let detail = `${resp.status}`;
    try {
      const body = await resp.json();
      detail = body.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new BffError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export function adminListSso(): Promise<AdminSsoList> {
  return authAdminRequest("/admin/sso");
}

export function adminCreateSso(body: {
  organization_id: string;
  provider_type: "saml" | "oidc";
  name: string;
  config: SsoConfigPayload;
  attribute_mapping: { email: string; name: string; groups: string };
  enabled?: boolean;
}): Promise<{ id: string }> {
  return authAdminRequest("/admin/sso", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminUpdateSso(
  id: string,
  body: {
    name?: string;
    enabled?: boolean;
    config?: SsoConfigPayload;
    attribute_mapping?: { email: string; name: string; groups: string };
  },
): Promise<{ success: boolean }> {
  return authAdminRequest(`/admin/sso/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function adminDeleteSso(id: string): Promise<{ success: boolean }> {
  return authAdminRequest(`/admin/sso/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

// --- Teams (AGENTS_17) -----------------------------------------------------
// The teams service owns team + membership + permission state. The SPA calls
// /bff/teams/* on the BFF origin; the BFF resolves the principal and forwards
// it as X-User-Id/X-User-Role/X-User-Org so the teams service enforces RBAC
// server-side. Non-members get 403 from the teams service.

export type TeamRole = "member" | "lead";

export interface TeamListItem {
  id: string;
  name: string;
  description: string | null;
  member_count: number;
  deal_count: number;
  my_role: TeamRole | "admin" | null;
}

export interface TeamListResponse {
  teams: TeamListItem[];
}

export interface TeamMember {
  user_id: string;
  name: string | null;
  email: string | null;
  role: TeamRole;
  joined_at: string;
  avatar_url?: string | null;
  last_active_at?: string | null;
}

export interface TeamMemberListResponse {
  members: TeamMember[];
  total: number;
}

export interface TeamDetail {
  id: string;
  name: string;
  description: string | null;
  organization_id: string;
  created_at: string;
  members: TeamMember[];
  deal_count: number;
  my_role: TeamRole | "admin" | null;
  my_permissions: string[];
}

export interface TeamDealSummary {
  id: string;
  company_name: string | null;
  status: string | null;
  created_at: string | null;
  assigned_by: { name: string } | null;
  analysis_count: number;
}

export interface TeamDealListResponse {
  deals: TeamDealSummary[];
}

export function listTeams(): Promise<TeamListResponse> {
  return request("/bff/teams");
}

export function createTeam(body: {
  name: string;
  description?: string | null;
}): Promise<{ id: string; name: string }> {
  return request("/bff/teams", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function getTeam(teamId: string): Promise<TeamDetail> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}`);
}

export function updateTeam(
  teamId: string,
  body: { name: string; description?: string | null },
): Promise<{ success: boolean }> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteTeam(teamId: string): Promise<{ success: boolean }> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}`, {
    method: "DELETE",
  });
}

export function listTeamMembers(teamId: string): Promise<TeamMemberListResponse> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}/members`);
}

export function addTeamMember(
  teamId: string,
  body: { user_id: string; role: TeamRole },
): Promise<{ success: boolean; joined_at: string }> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}/members`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function updateTeamMemberRole(
  teamId: string,
  userId: string,
  role: TeamRole,
): Promise<{ success: boolean }> {
  return request(
    `/bff/teams/${encodeURIComponent(teamId)}/members/${encodeURIComponent(userId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
    },
  );
}

export function removeTeamMember(
  teamId: string,
  userId: string,
): Promise<{ success: boolean }> {
  return request(
    `/bff/teams/${encodeURIComponent(teamId)}/members/${encodeURIComponent(userId)}`,
    { method: "DELETE" },
  );
}

export function listAvailableTeamMembers(
  teamId: string,
): Promise<{
  users: { id: string; name: string | null; email: string | null; is_member: boolean }[];
}> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}/members/available`);
}

export function listTeamDeals(teamId: string): Promise<TeamDealListResponse> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}/deals`);
}

export function assignTeamDeals(
  teamId: string,
  dealIds: string[],
): Promise<{ assigned_count: number }> {
  return request(`/bff/teams/${encodeURIComponent(teamId)}/deals`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ deal_ids: dealIds }),
  });
}

export function unassignTeamDeal(
  teamId: string,
  dealId: string,
): Promise<{ success: boolean }> {
  return request(
    `/bff/teams/${encodeURIComponent(teamId)}/deals/${encodeURIComponent(dealId)}`,
    { method: "DELETE" },
  );
}

// Permission guard helper (AGENTS_17 §2.6 portal UI).
export function hasPermission(perms: string[], permission: string): boolean {
  return perms.includes(permission);
}

// --- Integrations (AGENTS_18) ----------------------------------------------
// The integrations service owns webhook + data room + api key state. The SPA
// calls /bff/integrations/* on the BFF origin; the BFF resolves the principal
// and forwards it as X-User-Id/X-User-Role/X-User-Org so the integrations
// service enforces RBAC server-side. Cross-org access returns 403.

export type WebhookEvent =
  | "analysis.completed"
  | "analysis.failed"
  | "flag.detected"
  | "deal.created"
  | "deal.status_changed"
  | "document.uploaded"
  | "credit.low";

export interface WebhookListItem {
  id: string;
  name: string;
  url: string;
  events: WebhookEvent[];
  enabled: boolean;
  last_triggered_at: string | null;
  last_status: number | null;
  failure_count: number;
}

export interface WebhookListResponse {
  webhooks: WebhookListItem[];
}

export interface CreateWebhookResponse {
  id: string;
  name: string;
  secret: string;
}

export interface WebhookDeliveryListItem {
  id: string;
  event_type: string;
  status: "success" | "failed" | "pending";
  response_status: number | null;
  delivered_at: string | null;
  attempts: number;
}

export interface WebhookDeliveryListResponse {
  deliveries: WebhookDeliveryListItem[];
  total: number;
}

export interface WebhookTestResponse {
  success: boolean;
  response_status: number | null;
  error: string | null;
}

export type DataRoomProvider =
  | "datasite"
  | "intralinks"
  | "ansarada"
  | "google_drive"
  | "sharepoint";

export interface DataRoomListItem {
  id: string;
  provider: DataRoomProvider;
  name: string;
  last_sync_at: string | null;
  sync_status: string;
  document_count: number;
  enabled: boolean;
}

export interface DataRoomListResponse {
  connections: DataRoomListItem[];
}

export interface CreateDataRoomResponse {
  id: string;
  authorization_url: string | null;
}

export interface DataRoomDocumentListItem {
  id: string;
  name: string;
  path: string | null;
  size_bytes: number | null;
  last_modified_at: string | null;
  synced: boolean;
  fany_document_id: string | null;
}

export interface DataRoomDocumentListResponse {
  documents: DataRoomDocumentListItem[];
  total: number;
}

export interface ImportDocumentsResponse {
  imported_count: number;
  deals: {
    deal_id: string;
    document_id: string;
    fany_document_id: string;
    name: string;
  }[];
}

export interface ApiKeyListItem {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  expires_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface ApiKeyListResponse {
  api_keys: ApiKeyListItem[];
}

export interface CreateApiKeyResponse {
  id: string;
  name: string;
  key: string;
  key_prefix: string;
}

export interface ApiKeyUsageRow {
  endpoint: string;
  method: string;
  status_code: number;
  response_time_ms: number | null;
  created_at: string;
}

export interface ApiKeyUsageResponse {
  usage: ApiKeyUsageRow[];
  summary: { total_requests: number; by_endpoint: Record<string, number> };
}

export function listWebhooks(): Promise<WebhookListResponse> {
  return request("/bff/integrations/webhooks");
}

export function createWebhook(body: {
  name: string;
  url: string;
  events: WebhookEvent[];
  secret?: string | null;
}): Promise<CreateWebhookResponse> {
  return request("/bff/integrations/webhooks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function updateWebhook(
  webhookId: string,
  body: {
    name: string;
    url: string;
    events: WebhookEvent[];
    enabled: boolean;
  },
): Promise<{ success: boolean }> {
  return request(`/bff/integrations/webhooks/${encodeURIComponent(webhookId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteWebhook(webhookId: string): Promise<{ success: boolean }> {
  return request(
    `/bff/integrations/webhooks/${encodeURIComponent(webhookId)}`,
    { method: "DELETE" },
  );
}

export function listWebhookDeliveries(
  webhookId: string,
): Promise<WebhookDeliveryListResponse> {
  return request(
    `/bff/integrations/webhooks/${encodeURIComponent(webhookId)}/deliveries`,
  );
}

export function testWebhook(
  webhookId: string,
): Promise<WebhookTestResponse> {
  return request(
    `/bff/integrations/webhooks/${encodeURIComponent(webhookId)}/test`,
    { method: "POST" },
  );
}

export function listDataRooms(): Promise<DataRoomListResponse> {
  return request("/bff/integrations/data-rooms");
}

export function createDataRoom(body: {
  provider: DataRoomProvider;
  name: string;
  credentials: Record<string, unknown>;
  config?: Record<string, unknown>;
}): Promise<CreateDataRoomResponse> {
  return request("/bff/integrations/data-rooms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteDataRoom(connectionId: string): Promise<{ success: boolean }> {
  return request(
    `/bff/integrations/data-rooms/${encodeURIComponent(connectionId)}`,
    { method: "DELETE" },
  );
}

export function syncDataRoom(
  connectionId: string,
  folder?: string,
): Promise<{ sync_started: boolean; estimated_documents: number }> {
  const qs = folder ? `?folder=${encodeURIComponent(folder)}` : "";
  return request(
    `/bff/integrations/data-rooms/${encodeURIComponent(connectionId)}/sync${qs}`,
    { method: "POST" },
  );
}

export function listDataRoomDocuments(
  connectionId: string,
  params: { synced?: boolean; folder?: string } = {},
): Promise<DataRoomDocumentListResponse> {
  const qs = new URLSearchParams();
  if (params.synced !== undefined) qs.set("synced", String(params.synced));
  if (params.folder) qs.set("folder", params.folder);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request(
    `/bff/integrations/data-rooms/${encodeURIComponent(connectionId)}/documents${suffix}`,
  );
}

export function importDataRoomDocuments(
  connectionId: string,
  body: { document_ids: string[]; deal_id: string },
): Promise<ImportDocumentsResponse> {
  return request(
    `/bff/integrations/data-rooms/${encodeURIComponent(connectionId)}/documents/import`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function listApiKeys(): Promise<ApiKeyListResponse> {
  return request("/bff/integrations/api-keys");
}

export function createApiKey(body: {
  name: string;
  scopes: string[];
  expires_at?: string | null;
}): Promise<CreateApiKeyResponse> {
  return request("/bff/integrations/api-keys", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteApiKey(apiKeyId: string): Promise<{ success: boolean }> {
  return request(
    `/bff/integrations/api-keys/${encodeURIComponent(apiKeyId)}`,
    { method: "DELETE" },
  );
}

export function getApiKeyUsage(
  apiKeyId: string,
  params: { from?: string; to?: string } = {},
): Promise<ApiKeyUsageResponse> {
  const qs = new URLSearchParams();
  if (params.from) qs.set("from", params.from);
  if (params.to) qs.set("to", params.to);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return request(
    `/bff/integrations/api-keys/${encodeURIComponent(apiKeyId)}/usage${suffix}`,
  );
}

// ---- branding (AGENTS_19) --------------------------------------------------

export interface BrandConfig {
  logo_url: string | null;
  logo_url_dark: string | null;
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  font_family: string;
  custom_css: string | null;
  report_footer_text: string | null;
  report_footer_logo_url: string | null;
  email_from_name: string | null;
  email_reply_to: string | null;
}

export interface UpdateBrandConfigBody {
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  font_family: string;
  custom_css?: string | null;
  report_footer_text?: string | null;
  email_from_name?: string | null;
  email_reply_to?: string | null;
}

export interface LogoUploadResponse {
  logo_url: string;
  size_bytes: number;
}

export type DomainStatus = "pending" | "verified" | "active" | "failed";

export interface DnsInstructions {
  type: string;
  name: string;
  value: string;
}

export interface DomainListItem {
  id: string;
  domain: string;
  status: DomainStatus;
  verified_at: string | null;
  tls_provisioned_at: string | null;
  dns_instructions: DnsInstructions;
}

export interface DomainListResponse {
  domains: DomainListItem[];
}

export interface CreateDomainResponse {
  id: string;
  domain: string;
  verification_token: string;
  dns_instructions: DnsInstructions;
  cname_target: string;
}

export interface VerifyDomainResponse {
  verified: boolean;
  status: DomainStatus;
  dns_records: DnsInstructions[];
  next_step: string | null;
}

export interface TlsStatusResponse {
  provisioned: boolean;
  certificate_expiry: string | null;
  next_renewal_at: string | null;
}

export type EmailTemplateType =
  | "analysis_complete"
  | "invite"
  | "alert"
  | "password_reset";

export interface EmailTemplateListItem {
  type: EmailTemplateType;
  subject: string;
  has_custom: boolean;
  last_updated: string | null;
}

export interface EmailTemplateListResponse {
  templates: EmailTemplateListItem[];
}

export interface EmailTemplateResponse {
  type: EmailTemplateType;
  subject_template: string;
  body_template: string;
  variables: string[];
}

export interface PreviewEmailTemplateResponse {
  subject: string;
  body_html: string;
}

export function getBrandConfig(): Promise<BrandConfig> {
  return request("/bff/branding");
}

export function updateBrandConfig(body: UpdateBrandConfigBody): Promise<{ success: boolean }> {
  return request("/bff/branding", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function uploadLogo(
  assetKind: "logo" | "logo-dark",
  file: File,
): Promise<LogoUploadResponse> {
  const form = new FormData();
  form.append("file", file);
  return request(`/bff/branding/${assetKind}`, {
    method: "POST",
    body: form,
  });
}

export function deleteLogo(assetKind: "logo" | "logo-dark"): Promise<{ success: boolean }> {
  return request(`/bff/branding/${assetKind}`, { method: "DELETE" });
}

export function listDomains(): Promise<DomainListResponse> {
  return request("/bff/branding/domains");
}

export function createDomain(domain: string): Promise<CreateDomainResponse> {
  return request("/bff/branding/domains", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ domain }),
  });
}

export function verifyDomain(domainId: string): Promise<VerifyDomainResponse> {
  return request(`/bff/branding/domains/${encodeURIComponent(domainId)}/verify`, {
    method: "POST",
  });
}

export function deleteDomain(domainId: string): Promise<{ success: boolean }> {
  return request(`/bff/branding/domains/${encodeURIComponent(domainId)}`, {
    method: "DELETE",
  });
}

export function getDomainTlsStatus(domainId: string): Promise<TlsStatusResponse> {
  return request(`/bff/branding/domains/${encodeURIComponent(domainId)}/tls-status`);
}

export function listEmailTemplates(): Promise<EmailTemplateListResponse> {
  return request("/bff/branding/email-templates");
}

export function getEmailTemplate(
  templateType: EmailTemplateType,
): Promise<EmailTemplateResponse> {
  return request(`/bff/branding/email-templates/${templateType}`);
}

export function updateEmailTemplate(
  templateType: EmailTemplateType,
  body: { subject_template: string; body_template: string },
): Promise<{ success: boolean }> {
  return request(`/bff/branding/email-templates/${templateType}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteEmailTemplate(
  templateType: EmailTemplateType,
): Promise<{ success: boolean }> {
  return request(`/bff/branding/email-templates/${templateType}`, {
    method: "DELETE",
  });
}

export function previewEmailTemplate(
  templateType: EmailTemplateType,
  body: {
    subject_template: string;
    body_template: string;
    sample_data: Record<string, unknown>;
  },
): Promise<PreviewEmailTemplateResponse> {
  return request(`/bff/branding/email-templates/${templateType}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ---- notifications (PLAN_ADDITION_1 §15) ---------------------------------

export type NotificationType =
  | "analysis.completed"
  | "flag.detected"
  | "deal.invited"
  | "team.invited"
  | "credit.low"
  | "billing.renewal"
  | "system.maintenance";

export interface Notification {
  id: string;
  user_id: string;
  type: NotificationType;
  title: string;
  body: string;
  data: Record<string, unknown>;
  read_at: string | null;
  emailed_at: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  notifications: Notification[];
  total: number;
  unread: number;
  page: number;
  limit: number;
}

export interface NotificationPreferences {
  email_enabled: boolean;
  in_app_enabled: boolean;
  preferences: Record<string, unknown>;
}

export function listNotifications(
  page = 1,
  limit = 20,
): Promise<NotificationListResponse> {
  return request(
    `/bff/notifications?page=${encodeURIComponent(page)}&limit=${encodeURIComponent(limit)}`,
  );
}

export function getUnreadNotificationCount(): Promise<{ unread: number }> {
  return request("/bff/notifications/unread-count");
}

export function markNotificationRead(
  notificationId: string,
): Promise<Notification> {
  return request(`/bff/notifications/${notificationId}/read`, { method: "POST" });
}

export function markAllNotificationsRead(): Promise<{ success: boolean; marked: number }> {
  return request("/bff/notifications/read-all", { method: "POST" });
}

export function getNotificationPreferences(): Promise<NotificationPreferences> {
  return request("/bff/notifications/preferences");
}

export function updateNotificationPreferences(
  body: Partial<Pick<NotificationPreferences, "email_enabled" | "in_app_enabled">> & {
    preferences?: Record<string, unknown>;
  },
): Promise<NotificationPreferences> {
  return request("/bff/notifications/preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ---- PLAN_ADDITION_2: evidence / Q&A / flag lifecycle ----------------------

export interface EvidenceSourceRef {
  document_id: string;
  page: number | null;
  bbox: [number, number, number, number] | null;
  quote: string | null;
}
export interface Evidence {
  adjustment_id: string;
  deal_id: string | null;
  rule_id: string | null;
  rule_version: string | null;
  confidence: number | null;
  source_refs: EvidenceSourceRef[];
}

/** AGENTS_22: fetch the materiality-ranked meeting pack PDF WITH auth and open
 * it in a new tab (a plain link can't carry the bearer token). */
export async function downloadMeetingPack(dealId: string): Promise<void> {
  const token = getAccessToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(`/bff/deals/${encodeURIComponent(dealId)}/meeting-pack`, {
    method: "POST",
    headers,
  });
  if (!resp.ok) {
    if (resp.status === 401) {
      clearAccessToken();
      window.location.reload();
    }
    throw new BffError(`meeting pack ${resp.status}`, resp.status);
  }
  const url = URL.createObjectURL(await resp.blob());
  window.open(url, "_blank", "noreferrer");
}

export interface ShareLinkRow {
  id: string;
  deal_id: string;
  artifact: string;
  recipient_email: string;
  watermark: boolean;
  created_at: string;
  expires_at: string;
  revoked: boolean;
  access_count: number;
  last_access: string | null;
}

/** AGENTS_26: mint an expiring, watermarked share link. */
export function createShare(
  dealId: string,
  body: { artifact: string; recipient_email: string; expires_in_days?: number; watermark?: boolean },
): Promise<{ id: string; token: string; url: string; expires_at: string }> {
  return request(`/bff/deals/${encodeURIComponent(dealId)}/shares`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** AGENTS_26: the deal's share links + access log. */
export function listShares(dealId: string): Promise<{ deal_id: string; shares: ShareLinkRow[] }> {
  return request(`/bff/deals/${encodeURIComponent(dealId)}/shares`);
}

/** AGENTS_26: revoke a share link (dead immediately, durably). */
export function revokeShare(dealId: string, shareId: string): Promise<void> {
  return request(
    `/bff/deals/${encodeURIComponent(dealId)}/shares/${encodeURIComponent(shareId)}`,
    { method: "DELETE" },
  );
}

export interface BridgeStep {
  label: string;
  value: number;
  cumulative: number;
  /** AGENTS_20: adjustment ULID for evidence click-through; null on anchors. */
  adjustment_id: string | null;
}

/** AGENTS_20: the reported→adjusted EBITDA waterfall; each adjustment step is
 * clickable through to the evidence panel. */
export function getEbitdaBridge(dealId: string): Promise<{ deal_id: string; steps: BridgeStep[] }> {
  return request(`/bff/output/${encodeURIComponent(dealId)}/ebitda-bridge`);
}

/** AGENTS_23: a stage event on the pipeline progress tracker. */
export interface ProgressStage {
  stage: string;
  ts: string;
  [key: string]: unknown;
}

/** AGENTS_23: the run's stage tracker snapshot + preliminary flags. */
export interface RunProgress {
  run_id: string;
  stages: ProgressStage[];
  current_stage: string | null;
  stages_total: number;
  stages_done: number;
  preliminary_flags: Array<{ status: string; [key: string]: unknown }>;
  complete: boolean;
}

/** AGENTS_23: how far the run has advanced + any preliminary flags surfaced
 * before completion. Deal-scoped. */
export function getRunProgress(dealId: string, runId: string): Promise<RunProgress> {
  return request(
    `/bff/deals/${encodeURIComponent(dealId)}/runs/${encodeURIComponent(runId)}/progress`,
  );
}

/** AGENTS_20: rule + version + confidence + source refs behind a number. */
export function getEvidence(adjustmentId: string, dealId: string): Promise<Evidence> {
  return request(
    `/bff/evidence/${encodeURIComponent(adjustmentId)}?deal_id=${encodeURIComponent(dealId)}`,
  );
}

/** AGENTS_20: URL for the rendered source page PNG. NOTE: this endpoint
 * requires the BFF bearer token, which a browser `<img src>` cannot send (the
 * token is in sessionStorage, not a cookie). Use `fetchEvidencePagePng` to
 * display it inline; this raw URL is only for a `window.open`-style fallback. */
export function evidencePageUrl(
  documentId: string,
  page: number,
  dealId: string,
  adjustmentId?: string,
): string {
  const qs = new URLSearchParams({ deal_id: dealId });
  if (adjustmentId) qs.set("adjustment_id", adjustmentId);
  return `/bff/evidence/document/${encodeURIComponent(documentId)}/page/${page}?${qs.toString()}`;
}

/** AGENTS_20: fetch the rendered source page PNG WITH auth, as an object URL
 * suitable for `<img src>`. The caller must `URL.revokeObjectURL` it on unmount. */
export async function fetchEvidencePagePng(
  documentId: string,
  page: number,
  dealId: string,
  adjustmentId?: string,
): Promise<string> {
  const token = getAccessToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(evidencePageUrl(documentId, page, dealId, adjustmentId), { headers });
  if (!resp.ok) {
    if (resp.status === 401) {
      clearAccessToken();
      window.location.reload();
    }
    throw new BffError(`evidence page ${resp.status}`, resp.status);
  }
  return URL.createObjectURL(await resp.blob());
}

export interface QaCitation {
  document_id: string;
  page: number | null;
  quote: string | null;
}
export interface QaAnswer {
  question: string;
  deal_id: string;
  answer: string;
  citations: QaCitation[];
  confidence: number;
  found: boolean;
}

/** AGENTS_21: ask the data room; the answer carries citations (no citation, no claim). */
export function askDataRoom(dealId: string, question: string): Promise<QaAnswer> {
  return request(`/bff/deals/${encodeURIComponent(dealId)}/qa`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
}

export interface FlagState {
  flag_id: string;
  deal_id: string;
  status: string;
  assignee: string | null;
  resolution_note: string | null;
  resolved_at: string | null;
  updated_at: string;
}

/** AGENTS_22: the flag board (lifecycle states) for a deal. */
export function getFlagBoard(dealId: string): Promise<{ deal_id: string; flags: FlagState[] }> {
  return request(`/bff/deals/${encodeURIComponent(dealId)}/flag-board`);
}

export interface OpenFlagsDeal {
  deal_id: string;
  open_count: number;
  flags: FlagState[];
}

/** AGENTS_22 partner's Monday-morning view: open flags across all my deals. */
export function getOpenFlags(): Promise<{ total_open: number; deals: OpenFlagsDeal[] }> {
  return request(`/bff/flags/open`);
}

export function setFlagStatus(
  dealId: string,
  flagId: string,
  body: {
    status: string;
    assignee?: string;
    resolution_note?: string;
    rule_id?: string;
    rejection_reason?: RejectionReason;
  },
): Promise<FlagState> {
  return request(
    `/bff/deals/${encodeURIComponent(dealId)}/flags/${encodeURIComponent(flagId)}/status`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}
