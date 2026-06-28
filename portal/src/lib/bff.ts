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
  filename?: string;
  status?: string;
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
  userId: string,
  clientId: string,
  dealIds: string[] = [],
): Promise<string> {
  const resp = await request<{ access_token: string }>(
    "/bff/auth/token",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: userId,
        client_id: clientId,
        deal_ids: dealIds,
      }),
    },
  );
  setAccessToken(resp.access_token);
  return resp.access_token;
}

export function whoami(): Promise<{
  user_id: string;
  client_id: string;
  deal_ids: string[];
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

export function submitFeedback(body: {
  target_ulid: string;
  decision: "confirmed" | "rejected" | "modified";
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
