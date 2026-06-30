// User dashboard (AGENTS_12): deal pipeline, recent analyses, usage stats,
// and quick actions. Pure presentation over the /bff/dashboard/* endpoints;
// the BFF resolves the authenticated principal and scopes every widget.
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  dashboardPipeline,
  dashboardRecent,
  dashboardSummary,
  dashboardUsage,
  type DashboardPipeline,
  type DashboardRecent,
  type DashboardSummary,
  type DashboardUsage,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";
import { TeamSelector } from "./teams/TeamSelector";

interface Props {
  onNewDeal?: () => void;
  onUpload?: () => void;
}

const PIPELINE_ORDER = ["pending", "in_progress", "completed"] as const;

function pct(n: number | null): string {
  if (n === null || Number.isNaN(n)) return "—";
  const sign = n > 0 ? "+" : "";
  return `${sign}${(n * 100).toFixed(1)}%`;
}

function DegradedBadge({ names }: { names: string[] }) {
  if (!names.length) return null;
  return (
    <span
      className="ml-2 text-xs px-1.5 py-0.5 rounded bg-amber-100 text-amber-800"
      title={`Partial data: ${names.join(", ")}`}
    >
      degraded
    </span>
  );
}

export function Dashboard({ onNewDeal, onUpload }: Props) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [pipeline, setPipeline] = useState<DashboardPipeline | null>(null);
  const [recent, setRecent] = useState<DashboardRecent | null>(null);
  const [usage, setUsage] = useState<DashboardUsage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [teamId, setTeamId] = useState<string | null>(null);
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

  useEffect(() => {
    void load();
  }, [load, teamId]);

  if (error) {
    return (
      <section aria-label="Dashboard" className="space-y-4">
        <p role="alert" className="text-red-600">{error}</p>
      </section>
    );
  }

  if (!summary || !pipeline || !recent || !usage) {
    return (
      <section aria-label="Dashboard" className="space-y-4">
        <p className="text-gray-500">Loading dashboard…</p>
      </section>
    );
  }

  return (
    <section aria-label="Dashboard" className="space-y-6">
      {/* Hero summary */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Stat label="Deals" value={String(summary.deals_total)} />
        <Stat label="Active" value={String(summary.active)} />
        <Stat label="Completed" value={String(summary.completed)} />
        <Stat
          label="Credits left"
          value={`${summary.credits_remaining}`}
          hint={`${usage.deals_this_quarter}/${usage.deals_included} this quarter · ${summary.license_tier}`}
        />
      </div>

      {/* Quick actions */}
      <div className="flex flex-wrap gap-2">
        <button
          onClick={() => onNewDeal?.()}
          className="px-3 py-1.5 rounded bg-blue-600 text-white text-sm hover:bg-blue-700"
        >
          New deal
        </button>
        <button
          onClick={() => onUpload?.()}
          className="px-3 py-1.5 rounded border border-gray-300 bg-white text-sm hover:bg-gray-50"
        >
          Upload document
        </button>
        <button
          onClick={() => push("info", "Export queued (coming soon)")}
          className="px-3 py-1.5 rounded border border-gray-300 bg-white text-sm hover:bg-gray-50"
        >
          Export all analyses
        </button>
      </div>

      {/* Deal pipeline */}
      <div>
        <div className="flex items-center gap-3 mb-2">
          <h2 className="font-semibold text-sm">
            Deal pipeline <DegradedBadge names={pipeline.degraded} />
          </h2>
          <div className="w-56">
            <TeamSelector
              selectedTeamId={teamId}
              onChange={setTeamId}
              label="Filter by team"
            />
          </div>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {PIPELINE_ORDER.map((status) => {
            const col = pipeline.columns.find((c) => c.status === status) ?? {
              status,
              deals: [],
            };
            return (
              <div
                key={status}
                className="rounded border border-gray-200 bg-white p-3"
                aria-label={`Pipeline ${status}`}
              >
                <div className="text-xs uppercase tracking-wide text-gray-500 mb-2">
                  {status.replace("_", " ")} ({col.deals.length})
                </div>
                <ul className="space-y-2">
                  {col.deals.length === 0 && (
                    <li className="text-xs text-gray-400">No deals</li>
                  )}
                  {col.deals.map((d) => (
                    <li
                      key={d.deal_id}
                      className="rounded border border-gray-100 p-2 text-sm"
                    >
                      <div className="font-medium truncate">{d.company}</div>
                      <div className="flex justify-between text-xs text-gray-500">
                        <span>EBITDA Δ {pct(d.ebitda_delta_pct)}</span>
                        {d.latest_signal && (
                          <span title="Latest signal">{d.latest_signal}</span>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      </div>

      {/* Recent analyses */}
      <div>
        <h2 className="font-semibold text-sm mb-2">
          Recent analyses <DegradedBadge names={recent.degraded} />
        </h2>
        <ul className="divide-y divide-gray-100 rounded border border-gray-200 bg-white">
          {recent.analyses.length === 0 && (
            <li className="p-3 text-sm text-gray-400">No analyses yet</li>
          )}
          {recent.analyses.map((a) => (
            <li key={a.run_id} className="p-3 flex items-center justify-between text-sm">
              <div>
                <div className="font-medium">{a.company}</div>
                <div className="text-xs text-gray-500">
                  {a.finished_at ?? a.run_id}
                  {a.confidence !== null && (
                    <> · conf {(a.confidence * 100).toFixed(0)}%</>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-3">
                {a.signal && (
                  <span className="text-xs px-1.5 py-0.5 rounded bg-gray-100">
                    {a.signal}
                  </span>
                )}
                {a.one_page_pdf_url && (
                  <a
                    className="text-blue-600 text-xs hover:underline"
                    href={a.one_page_pdf_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    One-page
                  </a>
                )}
              </div>
            </li>
          ))}
        </ul>
      </div>

      {/* Usage */}
      <div>
        <h2 className="font-semibold text-sm mb-2">
          Usage <DegradedBadge names={usage.degraded} />
        </h2>
        <div className="rounded border border-gray-200 bg-white p-3 text-sm">
          <div>
            License tier: <strong>{usage.license_tier}</strong>
          </div>
          <div className="mt-1">
            Deals this quarter: {usage.deals_this_quarter} / {usage.deals_included}
            {usage.overage_deals > 0 && (
              <span className="ml-2 text-red-600">
                (+{usage.overage_deals} overage)
              </span>
            )}
          </div>
          <div className="mt-2 h-2 bg-gray-100 rounded overflow-hidden">
            <div
              className="h-2 bg-blue-600"
              style={{
                width: `${Math.min(
                  100,
                  usage.deals_included > 0
                    ? (usage.deals_this_quarter / usage.deals_included) * 100
                    : 0,
                )}%`,
              }}
            />
          </div>
        </div>
      </div>
    </section>
  );
}

function Stat({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="rounded border border-gray-200 bg-white p-3">
      <div className="text-xs uppercase tracking-wide text-gray-500">{label}</div>
      <div className="text-xl font-semibold">{value}</div>
      {hint && <div className="text-xs text-gray-500 mt-1">{hint}</div>}
    </div>
  );
}
