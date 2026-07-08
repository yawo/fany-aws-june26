// Data room checklist UI (AGENTS_10): analyst can view + edit the expected
// document checklist for a deal (create / mark requested) via the BFF ->
// AGENTS_01 checklist endpoints.
import { useEffect, useState } from "react";
import {
  BffError,
  downloadRequestList,
  downloadRequestListPdf,
  getCoverage,
  patchChecklist,
  setChecklist,
  type CoverageMap,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

const DEFAULT_TYPES = [
  "annual_report",
  "interim",
  "management_letter",
  "audit_opinion",
  "covenant_compliance",
];

interface Props {
  dealId: string;
}

export function Checklist({ dealId }: Props) {
  const [coverage, setCoverage] = useState<CoverageMap | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { push } = useToast();

  const refresh = async () => {
    setLoading(true);
    try {
      setCoverage(await getCoverage(dealId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load coverage");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dealId]);

  const ensureChecklist = async () => {
    try {
      await setChecklist(dealId, DEFAULT_TYPES);
      push("success", "Checklist created");
      await refresh();
    } catch (err) {
      handleError(err);
    }
  };

  const markRequested = async (kind: string) => {
    try {
      await patchChecklist(dealId, kind, "requested");
      push("info", `${kind} marked requested`);
      await refresh();
    } catch (err) {
      handleError(err);
    }
  };

  const downloadRequests = async () => {
    try {
      await downloadRequestList(dealId);
    } catch (err) {
      handleError(err);
    }
  };

  const downloadRequestsPdf = async () => {
    try {
      await downloadRequestListPdf(dealId);
    } catch (err) {
      handleError(err);
    }
  };

  const handleError = (err: unknown) => {
    if (err instanceof BffError && err.status === 401) {
      push("error", "Sign in to edit the checklist.");
    } else {
      push("error", err instanceof Error ? err.message : "Checklist action failed");
    }
  };

  if (loading) return <p className="text-gray-500">Loading coverage…</p>;
  if (error) {
    return (
      <div className="space-y-2">
        <p className="text-red-600">{error}</p>
        <button
          onClick={() => void ensureChecklist()}
          className="px-3 py-1 bg-blue-600 text-white rounded hover:bg-blue-700"
        >
          Create checklist
        </button>
      </div>
    );
  }
  if (!coverage) return null;

  const allKinds = new Set<string>();
  coverage.analysed.forEach((d) => d.kind && allKinds.add(d.kind));
  coverage.missing.forEach((d) => allKinds.add(d.kind));
  coverage.requested.forEach((d) => allKinds.add(d.kind));
  coverage.not_applicable.forEach((d) => allKinds.add(d.kind));

  const statusFor = (kind: string): string => {
    if (coverage.analysed.some((d) => d.kind === kind)) return "received";
    if (coverage.requested.some((d) => d.kind === kind)) return "requested";
    if (coverage.not_applicable.some((d) => d.kind === kind)) return "n/a";
    return "missing";
  };

  return (
    <section aria-label="Data room checklist" className="space-y-2">
      <header className="flex items-center justify-between flex-wrap gap-2">
        <h2 className="font-semibold">Data room checklist</h2>
        <span className="flex items-center gap-3">
          <span className="text-sm text-gray-500">
            {coverage.counts.analysed ?? 0} analysed ·{" "}
            {coverage.counts.missing ?? 0} missing ·{" "}
            {coverage.counts.requested ?? 0} requested
          </span>
          <button
            onClick={() => void downloadRequests()}
            className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50"
          >
            Download request list
          </button>
          <button
            onClick={() => void downloadRequestsPdf()}
            className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50"
          >
            PDF
          </button>
        </span>
      </header>
      <ul className="divide-y divide-gray-100 border border-gray-200 rounded">
        {Array.from(allKinds).map((kind) => {
          const status = statusFor(kind);
          return (
            <li
              key={kind}
              className="flex items-center justify-between px-3 py-2"
            >
              <span className="font-mono text-sm">{kind}</span>
              <span className="flex items-center gap-2">
                <StatusBadge status={status} />
                {status === "missing" && (
                  <button
                    onClick={() => void markRequested(kind)}
                    className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50"
                  >
                    Mark requested
                  </button>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function StatusBadge({ status }: { status: string }) {
  const color =
    status === "received"
      ? "bg-green-100 text-green-800"
      : status === "requested"
        ? "bg-amber-100 text-amber-800"
        : status === "n/a"
          ? "bg-gray-100 text-gray-600"
          : "bg-red-100 text-red-800";
  return (
    <span className={`text-xs px-2 py-1 rounded ${color}`}>{status}</span>
  );
}
