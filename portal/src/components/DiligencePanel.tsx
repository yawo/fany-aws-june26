// Diligence workstream panel + finding review (UX sprint 1+2), readiness +
// open-items action list and polish (UX sprint 3+4).
//
// Surfaces the DD engine (M3–M12) in the portal: the five workstreams with
// status/conclusion/reliability, and the finding register with the M5 review
// actions. Presentation honesty mirrors the report (M8): uncited amounts are
// withheld as "not assessed", feature-flag-disabled workstreams say so, and
// only accepted findings are conclusions.
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BffError,
  fetchEvidencePagePng,
  getDataRoomReadiness,
  getDiligence,
  listRuns,
  reviewFinding,
  type DataRoomReadiness,
  type DiligenceFinding,
  type DiligenceOpenItem,
  type DiligenceResult,
  type DiligenceSourceRef,
  type WorkstreamId,
} from "../lib/bff";
import { confidenceBand } from "../lib/format";
import TechCode from "./TechCode";
import { categoryInfo, categoryLabel, cleanMessage, docKindLabel, findingTitle, gradeLabel, readinessLabel, reliabilityLabel, reliabilityMeaning, statusLabel, workstreamLabel, WORKSTREAM_INFO } from "../lib/labels";
import { useToast } from "../hooks/useToast";

interface Props {
  dealId: string;
  /** Run started in this session; when absent the latest deal run is used. */
  runId?: string | null;
}

const WORKSTREAMS: { id: WorkstreamId; label: string }[] = (
  ["data_room", "financial_dd", "commercial_dd", "lbo_review", "spa_review"] as WorkstreamId[]
).map((id) => ({ id, label: workstreamLabel(id) }));

const REVIEW_STATUSES = [
  "proposed",
  "in_review",
  "accepted",
  "disputed",
  "rejected",
  "not_assessed",
];

const humanize = statusLabel;

function statusBadge(status: string): string {
  if (
    status === "complete" ||
    status === "supported" ||
    status === "accepted" ||
    status === "ready" ||
    status === "present"
  )
    return "fany-badge fany-badge--success";
  if (
    status === "blocked" ||
    status === "disputed" ||
    status === "rejected" ||
    status === "missing"
  )
    return "fany-badge fany-badge--warning";
  if (status === "partial" || status === "in_review" || status === "requested")
    return "fany-badge fany-badge--info";
  return "fany-badge fany-badge--neutral";
}

const GRADE_RANK: Record<string, number> = { A: 0, B: 1, C: 2, D: 3 };

/** Material findings first, then strongest evidence grade, then title. */
function sortFindings(list: DiligenceFinding[]): DiligenceFinding[] {
  return [...list].sort(
    (a, b) =>
      Number(b.is_material ?? false) - Number(a.is_material ?? false) ||
      (GRADE_RANK[a.support_grade ?? ""] ?? 4) -
        (GRADE_RANK[b.support_grade ?? ""] ?? 4) ||
      a.title.localeCompare(b.title),
  );
}

/** Blocking items first (most workstreams blocked), open before requested. */
function sortOpenItems(list: DiligenceOpenItem[]): DiligenceOpenItem[] {
  const rank = (i: DiligenceOpenItem) => (i.status === "open" ? 0 : 1);
  return [...list].sort(
    (a, b) =>
      b.blocking_workstreams.length - a.blocking_workstreams.length ||
      rank(a) - rank(b) ||
      a.title.localeCompare(b.title),
  );
}

function wsLabel(id: string): string {
  return workstreamLabel(id);
}

/** Plain-text seller request list (copy only — nothing is sent). */
export function buildRequestList(items: DiligenceOpenItem[]): string {
  const lines = [
    "Data room — outstanding requests",
    "",
    ...sortOpenItems(items).map((i, n) => {
      const blocks = i.blocking_workstreams.map(wsLabel).join(", ");
      const why = i.why_it_matters ? ` — ${i.why_it_matters}` : "";
      return `${n + 1}. ${i.title}${why}${blocks ? ` (blocks: ${blocks})` : ""}`;
    }),
  ];
  return lines.join("\n");
}

function conclusionFor(result: DiligenceResult, ws: WorkstreamId): string {
  switch (ws) {
    case "data_room":
      return result.ingestion_assessment?.readiness ?? "not_assessed";
    case "financial_dd":
      return result.conclusion_status;
    case "commercial_dd":
      return result.commercial_case?.status ?? "not_assessed";
    case "lbo_review":
      return result.model_assessment?.status ?? "not_assessed";
    case "spa_review":
      return result.spa_assessment?.status ?? "not_assessed";
  }
}

function reliabilityFor(result: DiligenceResult, ws: WorkstreamId): string {
  if (ws === "lbo_review" && result.model_assessment?.reliability_gate)
    return result.model_assessment.reliability_gate;
  if (ws === "data_room" || ws === "financial_dd")
    return result.reconciliation_assessment?.reliability ?? "not_assessed";
  return "—";
}

function citation(ref: DiligenceSourceRef): string {
  if (ref.kind === "document") {
    const loc =
      ref.page != null
        ? `p.${ref.page}`
        : ref.sheet
          ? `${ref.sheet}!${ref.cell_range ?? ""}`
          : "";
    return `Source document${loc ? `, ${loc}` : ""}`;
  }
  if (ref.kind === "external") return ref.external_title ?? ref.external_url ?? "external";
  if (ref.kind === "assumption") return `assumption: ${ref.label ?? ""}`;
  return cleanMessage(ref.label) || "Source";
}

function amountLabel(f: DiligenceFinding): string | null {
  if (f.amount == null && f.amount_low == null && f.amount_high == null)
    return null;
  // M8 rule: never render an uncited number.
  if (!f.source_refs || f.source_refs.length === 0)
    return "not assessed (no source citation)";
  const fmt = (n: number) =>
    n.toLocaleString("en", { maximumFractionDigits: 0 });
  const cur = f.currency ?? "";
  if (f.amount != null) return `${fmt(f.amount)} ${cur}`.trim();
  return `${fmt(f.amount_low ?? 0)}–${fmt(f.amount_high ?? 0)} ${cur}`.trim();
}

export function DiligencePanel({ dealId, runId }: Props) {
  const [result, setResult] = useState<DiligenceResult | null>(null);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "empty" | "error">(
    "loading",
  );
  const [error, setError] = useState<string | null>(null);
  const [wsFilter, setWsFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [itemWsFilter, setItemWsFilter] = useState<string>("all");
  const [readiness, setReadiness] = useState<DataRoomReadiness | null>(null);
  const [readinessState, setReadinessState] = useState<
    "loading" | "ready" | "unavailable"
  >("loading");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const { push } = useToast();

  const load = useCallback(async () => {
    setState("loading");
    try {
      let rid = runId ?? null;
      if (!rid) {
        const { runs } = await listRuns();
        const mine = runs
          .filter((r) => r.deal_id === dealId)
          .sort((a, b) => (b.started_at ?? "").localeCompare(a.started_at ?? ""));
        rid = mine[0]?.run_id ?? null;
      }
      if (!rid) {
        setState("empty");
        return;
      }
      const body = await getDiligence(dealId, rid);
      setActiveRunId(rid);
      setResult(body.diligence_result);
      setState("ready");
    } catch (err) {
      if (err instanceof BffError && err.status === 404) {
        // Legacy run or diligence not run yet: honest empty state.
        setState("empty");
        return;
      }
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to view diligence."
          : err instanceof Error
            ? err.message
            : "Failed to load diligence",
      );
      setState("error");
    }
  }, [dealId, runId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Readiness is a live inventory view (M6), independent of the run result:
  // a failure here must not hide the diligence panel.
  useEffect(() => {
    let cancelled = false;
    setReadinessState("loading");
    getDataRoomReadiness(dealId)
      .then((body) => {
        if (cancelled) return;
        setReadiness(body);
        setReadinessState("ready");
      })
      .catch(() => {
        if (!cancelled) setReadinessState("unavailable");
      });
    return () => {
      cancelled = true;
    };
  }, [dealId]);

  const findings = useMemo(() => {
    if (!result) return [];
    return sortFindings(
      result.findings.filter(
        (f) =>
          (wsFilter === "all" || f.workstream === wsFilter) &&
          (statusFilter === "all" || f.status === statusFilter),
      ),
    );
  }, [result, wsFilter, statusFilter]);

  async function copyRequestList(items: DiligenceOpenItem[]) {
    try {
      await navigator.clipboard.writeText(buildRequestList(items));
      push("success", "Request list copied — paste it into your seller email");
    } catch {
      push("error", "Could not copy the request list");
    }
  }

  function openCitation(ref: DiligenceSourceRef) {
    if (!ref.document_id || ref.page == null) return;
    // Same authenticated pattern as DealQA: fetch PNG, open object URL.
    void fetchEvidencePagePng(ref.document_id, ref.page, dealId)
      .then((url) => window.open(url, "_blank", "noreferrer"))
      .catch(() => push("error", "Could not load source page"));
  }

  async function review(f: DiligenceFinding, status: string) {
    if (!activeRunId) return;
    setBusy(f.id);
    const note = notes[f.id]?.trim();
    try {
      const outcome = await reviewFinding(dealId, activeRunId, f.id, {
        status,
        ...(note ? { reviewer_note: note } : {}),
      });
      push(
        "success",
        outcome.changed
          ? `Finding ${statusLabel(status).toLowerCase()} — recorded in the audit trail`
          : `Finding already ${statusLabel(status).toLowerCase()}`,
      );
      await load();
    } catch (err) {
      push(
        "error",
        err instanceof Error ? err.message : "Review failed",
      );
    } finally {
      setBusy(null);
    }
  }

  if (state === "loading")
    return (
      <div aria-busy="true" aria-label="Loading diligence">
        <div className="fany-loading" aria-hidden="true">
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
        </div>
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>
          Loading diligence…
        </p>
      </div>
    );
  if (state === "error") return <p role="alert">{error}</p>;
  if (state === "empty" || !result)
    return (
      <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>
        No diligence result yet. Start a run — workstreams, findings and review
        will appear here. Legacy runs without diligence stay not assessed.
      </p>
    );

  const openItems = result.open_items.filter(
    (i) => i.status === "open" || i.status === "requested",
  );

  return (
    <div className="fany-stack">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.5rem",
        }}
      >
        <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
          Overall conclusion{" "}
          <span className={statusBadge(result.conclusion_status)}>
            {statusLabel(result.conclusion_status)}<TechCode code={result.conclusion_status} />
          </span>{" "}
          · figures reliability{" "}
          <strong title={reliabilityMeaning(result.reconciliation_assessment?.reliability ?? "not_assessed")}>
            {reliabilityLabel(result.reconciliation_assessment?.reliability ?? "not_assessed")}<TechCode code={result.reconciliation_assessment?.reliability ?? "not_assessed"} />
          </strong>{" "}
          · {openItems.length} item{openItems.length === 1 ? "" : "s"} still to resolve
          <span className="diligence-finding__meta" style={{ display: "block", marginTop: "0.25rem" }}>
            {reliabilityMeaning(result.reconciliation_assessment?.reliability ?? "not_assessed")}{" "}
            Only findings you accept become conclusions.
          </span>
        </span>
        <button type="button" className="fany-btn fany-btn--ghost fany-btn--sm" onClick={() => void load()}>
          Refresh
        </button>
      </div>

      <div
        className="diligence-workstreams"
        role="list"
        aria-label="Diligence workstreams"
      >
        {WORKSTREAMS.map(({ id, label }) => {
          const stage = result.stages.find((s) => s.workstream === id);
          const selected = result.selected_workstreams.includes(id);
          const status = stage?.status ?? (selected ? "pending" : "skipped");
          const notEnabled = stage?.reason === "feature_flag_disabled";
          const wsFindings = result.findings.filter((f) => f.workstream === id);
          const byStatus = REVIEW_STATUSES.map((s) => ({
            s,
            n: wsFindings.filter((f) => f.status === s).length,
          })).filter((x) => x.n > 0);
          const wsOpen = openItems.filter((i) =>
            i.blocking_workstreams.includes(id),
          ).length;
          return (
            <article key={id} className="diligence-ws" role="listitem">
              <header>
                <strong>{label}<TechCode code={id} /></strong>
                <span className={statusBadge(status)}>
                  {notEnabled ? "Not enabled" : humanize(status)}<TechCode code={notEnabled ? "feature_flag_disabled" : status} />
                </span>
              </header>
              <p className="diligence-ws__reason">{WORKSTREAM_INFO[id]?.checks}</p>
              {stage?.reason && !notEnabled && (
                <p className="diligence-ws__reason">{cleanMessage(stage.reason)}</p>
              )}
              {notEnabled && (
                <p className="diligence-ws__reason">
                  Opt-in workstream — not enabled for this deployment.
                </p>
              )}
              <dl>
                <div>
                  <dt>Conclusion</dt>
                  <dd>{statusLabel(conclusionFor(result, id))}<TechCode code={conclusionFor(result, id)} /></dd>
                </div>
                <div>
                  <dt>Reliability</dt>
                  <dd>{reliabilityFor(result, id) === "—" ? "—" : reliabilityLabel(reliabilityFor(result, id))}</dd>
                </div>
                <div>
                  <dt>Findings</dt>
                  <dd>
                    {wsFindings.length}
                    {byStatus.length > 0 &&
                      ` (${byStatus.map((x) => `${x.n} ${statusLabel(x.s).toLowerCase()}`).join(", ")})`}
                  </dd>
                </div>
                <div>
                  <dt>Open items</dt>
                  <dd>{wsOpen}</dd>
                </div>
              </dl>
            </article>
          );
        })}
      </div>

      <section aria-label="Data room readiness" className="diligence-section">
        <h3 className="fany-section-title">
          Data room readiness{" "}
          {readiness && (
            <span className={statusBadge(readiness.readiness)}>
              {readinessLabel(readiness.readiness)}<TechCode code={readiness.readiness} />
            </span>
          )}
        </h3>
        {readinessState === "loading" && (
          <p className="diligence-finding__meta" aria-busy="true">
            Loading readiness…
          </p>
        )}
        {readinessState === "unavailable" && (
          <p className="diligence-finding__meta">
            Readiness unavailable — run conclusion above still applies
            {result.ingestion_assessment?.readiness
              ? ` (at run time: ${readinessLabel(String(result.ingestion_assessment.readiness))})`
              : ""}
            .
          </p>
        )}
        {readinessState === "ready" && readiness && (
          <>
            <ul className="diligence-readiness">
              {(readiness.groups ?? []).map((g) => (
                <li key={g.group}>
                  <span>{workstreamLabel(g.group) === g.group ? statusLabel(g.group) : g.group === "annual_report" || g.group === "audit_opinion" || g.group === "interim" ? ({annual_report:"Annual report",audit_opinion:"Audit opinion",interim:"Interim accounts"} as Record<string,string>)[g.group] : statusLabel(g.group)}</span>
                  <span className={statusBadge(g.status)}>
                    {humanize(g.status)}
                    {g.status === "present" &&
                      ` · ${g.document_ulids?.length ?? 0} doc${(g.document_ulids?.length ?? 0) === 1 ? "" : "s"}`}
                  </span>
                </li>
              ))}
            </ul>
            {(readiness.missing_periods ?? []).length > 0 && (
              <p className="diligence-finding__meta">
                Missing periods:{" "}
                {(readiness.missing_periods ?? [])
                  .map((m) => `${docKindLabel(m.group)} ${m.period}`)
                  .join(", ")}
              </p>
            )}
            <p className="diligence-finding__meta">
              {readiness.counts?.documents ?? 0} documents ·{" "}
              {readiness.counts?.unknown_classifications ?? 0} unclassified document
              {(readiness.counts?.unknown_classifications ?? 0) === 1 ? "" : "s"} ·{" "}
              {readiness.counts?.review_required ?? 0} review required ·{" "}
              {readiness.counts?.failed ?? 0} extraction failed
            </p>
          </>
        )}
      </section>

      <section aria-label="Open items" className="diligence-section">
        <div className="diligence-section__head">
          <h3 className="fany-section-title">
            Open items ({openItems.length})
          </h3>
          <label className="fany-label" style={{ marginBottom: 0 }}>
            Blocking
            <select
              className="fany-input"
              value={itemWsFilter}
              onChange={(e) => setItemWsFilter(e.target.value)}
            >
              <option value="all">All workstreams</option>
              {WORKSTREAMS.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="fany-btn fany-btn--secondary fany-btn--sm"
            disabled={openItems.length === 0}
            onClick={() => void copyRequestList(openItems)}
          >
            Copy request list
          </button>
        </div>
        {openItems.length === 0 ? (
          <p className="diligence-finding__meta">
            No open items — nothing outstanding for the seller.
          </p>
        ) : (
          <ul className="diligence-open-items">
            {sortOpenItems(
              openItems.filter(
                (i) =>
                  itemWsFilter === "all" ||
                  i.blocking_workstreams.includes(itemWsFilter as WorkstreamId),
              ),
            ).map((i) => {
              const related = (i.related_finding_ids ?? [])
                .map((id) => result.findings.find((f) => f.id === id)?.title)
                .filter(Boolean);
              return (
                <li key={i.id} className="diligence-open-item">
                  <div className="diligence-finding__head">
                    <strong>{cleanMessage(i.title)}</strong>
                    <span className={statusBadge(i.status)}>
                      {humanize(i.status)}
                    </span>
                    {i.blocking_workstreams.length > 0 && (
                      <span className="fany-badge fany-badge--warning">
                        Blocks {i.blocking_workstreams.map(wsLabel).join(", ")}
                      </span>
                    )}
                  </div>
                  {i.why_it_matters && (
                    <p className="diligence-finding__desc"><strong>Why it matters:</strong> {cleanMessage(i.why_it_matters)}</p>
                  )}
                  <p className="diligence-finding__meta">
                    Owner: {i.owner ? cleanMessage(i.owner) : "not assigned yet"}
                    {related.length > 0 &&
                      ` · linked finding: ${related.join(", ")}`}
                  </p>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <div
        style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "end" }}
      >
        <label className="fany-label" style={{ marginBottom: 0 }}>
          Workstream
          <select
            className="fany-input"
            value={wsFilter}
            onChange={(e) => setWsFilter(e.target.value)}
          >
            <option value="all">All workstreams</option>
            {WORKSTREAMS.map((w) => (
              <option key={w.id} value={w.id}>
                {w.label}
              </option>
            ))}
          </select>
        </label>
        <label className="fany-label" style={{ marginBottom: 0 }}>
          Review status
          <select
            className="fany-input"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="all">All statuses</option>
            {REVIEW_STATUSES.map((s) => (
              <option key={s} value={s}>
                {humanize(s)}
              </option>
            ))}
          </select>
        </label>
        <span style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
          {findings.length} finding{findings.length === 1 ? "" : "s"} — only
          accepted findings are conclusions.
        </span>
      </div>

      {findings.length === 0 ? (
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>
          No findings match this filter.
        </p>
      ) : (
        <ul className="diligence-findings">
          {findings.map((f) => {
            const amount = amountLabel(f);
            return (
              <li key={f.id} className="diligence-finding">
                <div className="diligence-finding__head">
                  <strong title={f.title}>{findingTitle(f.title, f.category)}<TechCode code={f.category} /></strong>
                  <span className={statusBadge(f.status)}>{humanize(f.status)}<TechCode code={f.status} /></span>
                  <span
                    className="fany-badge fany-badge--neutral"
                    title="Evidence support grade (B precise citation, C system-only, D uncited)"
                  >
                    {gradeLabel(f.support_grade)}{f.support_grade && <TechCode code={`grade ${f.support_grade}`} />}
                  </span>
                  {f.is_material && (
                    <span className="fany-badge fany-badge--warning">Material</span>
                  )}
                </div>
                <p className="diligence-finding__meta">
                  {workstreamLabel(f.workstream)}<TechCode code={f.workstream} />
                  {" · "}
                  <span title={f.category}>{categoryLabel(f.category)}</span>
                  {f.entity ? ` · ${f.entity}` : ""}
                  {f.period ? ` · ${f.period}` : ""}
                  {` · confidence ${confidenceBand(f.confidence)}`}
                  {amount ? ` · ${amount}` : ""}
                </p>
                <p className="diligence-finding__desc"><strong>What we checked:</strong> {categoryInfo(f.category).checked}</p>
                {f.description && cleanMessage(f.description) && (
                  <p className="diligence-finding__desc"><strong>What we found:</strong> {cleanMessage(f.description)}</p>
                )}
                <p className="diligence-finding__desc"><strong>Why it matters:</strong> {categoryInfo(f.category).why}</p>
                <p className="diligence-finding__desc"><strong>Next step:</strong> {categoryInfo(f.category).next}</p>
                {f.source_refs.length > 0 ? (
                  <ul className="diligence-finding__citations" aria-label="Sources">
                    {f.source_refs.map((r) => (
                      <li key={r.id}>
                        {r.kind === "document" && r.document_id && r.page != null ? (
                          <button
                            type="button"
                            className="diligence-citation-link"
                            aria-label={`Open source page for ${f.title}: ${citation(r)}`}
                            onClick={() => openCitation(r)}
                          >
                            {citation(r)} ↗
                          </button>
                        ) : (
                          citation(r)
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="diligence-finding__meta">No source citation.</p>
                )}
                {f.status === "disputed" && (
                  <p className="diligence-finding__hint">
                    You disputed this — the overall conclusion stays “partly complete” until it is resolved.
                  </p>
                )}
                {f.reviewer && (
                  <p className="diligence-finding__meta">
                    Reviewed by {f.reviewer}
                    {f.reviewer_note ? `: ${f.reviewer_note}` : ""}
                  </p>
                )}
                <div className="diligence-finding__actions">
                  <input
                    type="text"
                    className="fany-input"
                    placeholder="Your note (required to accept without evidence)…"
                    aria-label={`Reviewer note for ${f.title}`}
                    value={notes[f.id] ?? ""}
                    onChange={(e) =>
                      setNotes((n) => ({ ...n, [f.id]: e.target.value }))
                    }
                  />
                  {(["accepted", "disputed", "rejected"] as const).map((s) => (
                    <button
                      key={s}
                      type="button"
                      className={
                        s === "accepted"
                          ? "fany-btn fany-btn--primary fany-btn--sm"
                          : "fany-btn fany-btn--secondary fany-btn--sm"
                      }
                      disabled={busy === f.id || f.status === s}
                      onClick={() => void review(f, s)}
                    >
                      {s === "accepted" ? "Accept" : s === "disputed" ? "Dispute" : "Reject"}
                    </button>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
