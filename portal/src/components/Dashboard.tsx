import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  dashboardPipeline,
  dashboardRecent,
  dashboardSummary,
  dashboardUsage,
  getDiligence,
  type ActiveDeal,
  type DashboardPipeline,
  type DashboardRecent,
  type DashboardSummary,
  type DashboardUsage,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";
import { TeamSelector } from "./teams/TeamSelector";
import { OpenFlagsWidget } from "./OpenFlagsWidget";
import { RulesChangelog } from "./RulesChangelog";
import { Tooltip } from "./Tooltip";
import { confidenceBand, pct } from "../lib/format";
import TechCode from "./TechCode";
import { categoryLabel, reliabilityLabel, readinessLabel, statusLabel } from "../lib/labels";

interface Props {
  onNewDeal?: () => void;
  onUpload?: () => void;
  onSelectDeal?: (deal: ActiveDeal) => void;
}

const PIPELINE_ORDER = ["pending", "in_progress", "completed"] as const;

function DegradedBadge({ names }: { names: string[] }) {
  if (!names.length) return null;
  return (
    <span className="fany-badge fany-badge--warning" title={`Partial data: ${names.join(", ")}`}>
      partial data
    </span>
  );
}

export function Dashboard({ onNewDeal, onUpload, onSelectDeal }: Props) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [pipeline, setPipeline] = useState<DashboardPipeline | null>(null);
  const [recent, setRecent] = useState<DashboardRecent | null>(null);
  const [usage, setUsage] = useState<DashboardUsage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [teamId, setTeamId] = useState<string | null>(null);
  const [dealMeta, setDealMeta] = useState<
    Record<string, { findings: number; reliability: string; readiness: string }>
  >({});
  const { push } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const [s, p, r, u] = await Promise.all([
        dashboardSummary(),
        dashboardPipeline(teamId),
        dashboardRecent(10),
        dashboardUsage(),
      ]);
      setSummary(s);
      setPipeline(p);
      // Enrich deal cards with diligence headline (findings/reliability/
      // readiness) from each deal's latest run; failures stay silent.
      const cards = p.columns.flatMap((c) => c.deals).filter((d) => d.latest_run_id);
      void Promise.all(
        cards.map(async (d) => {
          try {
            const body = await getDiligence(d.deal_id, d.latest_run_id as string);
            const r = body.diligence_result;
            return [d.deal_id, {
              findings: r.findings.length,
              reliability: r.reconciliation_assessment?.reliability ?? "not assessed",
              readiness: r.ingestion_assessment?.readiness ?? "not assessed",
            }] as const;
          } catch {
            return null;
          }
        }),
      ).then((rows) =>
        setDealMeta(Object.fromEntries(rows.filter(Boolean) as [string, { findings: number; reliability: string; readiness: string }][])),
      );
      setRecent(r);
      setUsage(u);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view your dashboard.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load dashboard");
      }
    }
  }, [teamId]);

  useEffect(() => { void load(); }, [load, teamId]);

  if (error) {
    return (
      <section aria-label="Dashboard">
        <p role="alert" style={{ color: "var(--text-danger)" }}>{error}</p>
      </section>
    );
  }

  if (!summary || !pipeline || !recent || !usage) {
    return (
      <section aria-label="Dashboard">
        <div className="fany-loading">
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span className="fany-loading__dot" />
          <span style={{ marginLeft: "0.5rem" }}>Loading dashboard…</span>
        </div>
      </section>
    );
  }

  return (
    <section aria-label="Dashboard" className="fany-stack fany-stack--loose">
      {/* Stats row */}
      <div className="fany-stats-grid">
        <div className="fany-stat fade-in">
          <div className="fany-stat__label">Total Deals</div>
          <div className="fany-stat__value">{summary.deals_total}</div>
        </div>
        <div className="fany-stat fade-in stagger-1">
          <div className="fany-stat__label">Active</div>
          <div className="fany-stat__value">{summary.active}</div>
        </div>
        <div className="fany-stat fade-in stagger-2">
          <div className="fany-stat__label">Completed</div>
          <div className="fany-stat__value">{summary.completed}</div>
        </div>
        <div className="fany-stat fade-in stagger-3">
          <div className="fany-stat__label">Credits Left</div>
          <div className="fany-stat__value">{summary.credits_remaining}</div>
          <div className="fany-stat__hint">{usage.deals_this_quarter}/{usage.deals_included} this quarter · {summary.license_tier}</div>
        </div>
      </div>

      {summary.deals_total === 0 && (
        <div className="fany-empty fade-in">
          <p className="fany-empty__text">
            No deals in your organization yet. Create a deal and upload its
            data room — findings, citations and readiness will appear here.
          </p>
          <button onClick={() => onNewDeal?.()} className="fany-btn fany-btn--primary">
            Create your first deal
          </button>
        </div>
      )}

      {/* Quick actions */}
      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
        <button onClick={() => onNewDeal?.()} className="fany-btn fany-btn--primary">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
          New deal
        </button>
        <button onClick={() => onUpload?.()} className="fany-btn fany-btn--secondary">Upload document</button>
        <button onClick={() => push("info", "Export queued (coming soon)")} className="fany-btn fany-btn--secondary">Export all</button>
      </div>

      {/* Rules engine transparency chip (Moat 2 trust mechanic). */}
      <RulesChangelog />

      {/* Open flags across my deals (partner's Monday-morning view). */}
      <OpenFlagsWidget
        onSelectDeal={(dealId) =>
          onSelectDeal?.({ deal_id: dealId, company: dealId, status: "in_progress" })
        }
      />

      {/* Pipeline */}
      <div>
        <div className="fany-section-head">
          <h2 className="fany-section-title">
            Deal Pipeline
            <Tooltip text="Kanban-style view of your active deals grouped by status. Click a deal to open its workspace." />
            <DegradedBadge names={pipeline.degraded} />
          </h2>
          <div style={{ width: "14rem" }}>
            <TeamSelector selectedTeamId={teamId} onChange={setTeamId} label="Filter by team" />
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(14rem, 1fr))", gap: "0.75rem" }}>
          {PIPELINE_ORDER.map((status) => {
            const col = pipeline.columns.find((c) => c.status === status) ?? { status, deals: [] };
            return (
              <div key={status} className="fany-pipeline-col" aria-label={`Pipeline ${statusLabel(status)}`}>
                <div className="fany-pipeline-col__header">
                  {statusLabel(status)}<TechCode code={status} /> ({col.deals.length})
                </div>
                {col.deals.length === 0 && (
                  <p style={{ fontSize: "0.75rem", color: "var(--text-tertiary)", margin: 0 }}>No deals</p>
                )}
                {col.deals.map((d) => (
                  <button
                    key={d.deal_id}
                    className="fany-pipeline-card"
                    onClick={() => onSelectDeal?.({ deal_id: d.deal_id, company: d.company, status: col.status, ebitda_delta_pct: d.ebitda_delta_pct })}
                  >
                    <div style={{ fontWeight: 600, fontSize: "0.82rem", marginBottom: "0.25rem", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{d.company}</div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.72rem", color: "var(--text-tertiary)" }}>
                      <span>EBITDA Δ {pct(d.ebitda_delta_pct)}</span>
                      {d.latest_signal && <span className="fany-badge fany-badge--neutral">{categoryLabel(d.latest_signal)}<TechCode code={d.latest_signal} /></span>}
                    </div>
                    {dealMeta[d.deal_id] && (
                      <div className="deal-card__meta">
                        <span>{dealMeta[d.deal_id].findings} finding{dealMeta[d.deal_id].findings===1?"":"s"} to review</span>
                        <span>Figures: {reliabilityLabel(dealMeta[d.deal_id].reliability)}<TechCode code={dealMeta[d.deal_id].reliability} /></span>
                        <span>Data room: {readinessLabel(dealMeta[d.deal_id].readiness)}<TechCode code={dealMeta[d.deal_id].readiness} /></span>
                      </div>
                    )}
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      </div>

      {/* Recent analyses */}
      <div>
        <h2 className="fany-section-title" style={{ marginBottom: "0.75rem" }}>
          Recent Analyses
          <Tooltip text="Last 10 completed analyses with confidence scores. Click a row to reopen its deal." />
          <DegradedBadge names={recent.degraded} />
        </h2>
        <div className="fany-list">
          {recent.analyses.length === 0 && (
            <div className="fany-list__item" style={{ color: "var(--text-tertiary)", fontSize: "0.82rem" }}>No analyses yet</div>
          )}
          {recent.analyses.map((a) => (
            <div
              key={a.run_id}
              className="fany-list__item"
              role="button"
              tabIndex={0}
              style={{ cursor: "pointer" }}
              onClick={() => onSelectDeal?.({ deal_id: a.deal_id, company: a.company, status: "completed" })}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectDeal?.({ deal_id: a.deal_id, company: a.company, status: "completed" });
                }
              }}
            >
              <div>
                <div style={{ fontWeight: 600, fontSize: "0.85rem" }}>{a.company}</div>
                <div style={{ fontSize: "0.72rem", color: "var(--text-tertiary)" }}>
                  {a.finished_at ? new Date(a.finished_at).toLocaleString("en-GB") : "Analysis"}
                  {a.confidence !== null && <> · confidence {confidenceBand(a.confidence)}</>}
                </div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                {a.signal && <span className="fany-badge fany-badge--info">{categoryLabel(a.signal)}<TechCode code={a.signal} /></span>}
                {a.one_page_pdf_url && (
                  <a
                    className="fany-btn fany-btn--ghost fany-btn--sm"
                    href={a.one_page_pdf_url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ textDecoration: "none" }}
                    onClick={(e) => e.stopPropagation()}
                  >
                    One-page
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Usage */}
      <div>
        <h2 className="fany-section-title" style={{ marginBottom: "0.75rem" }}>
          Usage
          <Tooltip text="Quarterly deal credit consumption against your plan limit." />
          <DegradedBadge names={usage.degraded} />
        </h2>
        <div className="fany-card">
          <div style={{ fontSize: "0.85rem" }}>
            Plan: <strong>{statusLabel(usage.license_tier)}</strong>
          </div>
          <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)", marginTop: "0.35rem" }}>
            Deals this quarter: {usage.deals_this_quarter} / {usage.deals_included}
            {usage.overage_deals > 0 && (
              <span style={{ marginLeft: "0.5rem", color: "var(--text-danger)" }}>
                (+{usage.overage_deals} overage)
              </span>
            )}
          </div>
          <div className="fany-progress" style={{ marginTop: "0.75rem" }}>
            <div
              className="fany-progress__bar"
              style={{
                width: `${Math.min(100, usage.deals_included > 0 ? (usage.deals_this_quarter / usage.deals_included) * 100 : 0)}%`,
              }}
            />
          </div>
        </div>
      </div>
    </section>
  );
}
