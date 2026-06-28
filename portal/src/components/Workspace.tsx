// Deal workspace (AGENTS_10): status of run (AGENTS_05), list of documents,
// one-page + analysis pack PDFs (AGENTS_09), Excel download (AGENTS_07).
// Polls run status (usePolling) so completion is reflected without a refresh.
import { useCallback, useState } from "react";
import {
  BffError,
  buildPack,
  getRun,
  listDocuments,
  startRun,
  type DocumentRef,
  type OutputBundle,
  type RunSummary,
} from "../lib/bff";
import { usePolling } from "../hooks/usePolling";
import { useToast } from "../hooks/useToast";
import { Upload } from "./Upload";

interface Props {
  dealId: string;
  clientId: string;
}

export function Workspace({ dealId, clientId }: Props) {
  const [docs, setDocs] = useState<DocumentRef[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [pack, setPack] = useState<OutputBundle | null>(null);
  const [busy, setBusy] = useState<"run" | "pack" | null>(null);
  const { push } = useToast();

  const loadDocs = useCallback(async () => {
    const body = await listDocuments(dealId);
    setDocs(body.documents);
    return body;
  }, [dealId]);

  const { data: run, loading: runLoading } = usePolling<RunSummary>(
    async () => {
      if (!runId) throw new Error("no run");
      return getRun(runId);
    },
    2000,
    [runId],
  );

  const refreshDocs = () => void loadDocs().catch(() => undefined);

  const startDealRun = async () => {
    setBusy("run");
    try {
      const started = await startRun(dealId);
      setRunId(started.run_id);
      push("info", `Run ${started.run_id} started`);
    } catch (err) {
      handleError(err, "Could not start run");
    } finally {
      setBusy(null);
    }
  };

  const buildOutputPack = async () => {
    setBusy("pack");
    try {
      const bundle = await buildPack(dealId);
      setPack(bundle);
      push("success", "Output pack built");
    } catch (err) {
      handleError(err, "Could not build pack");
    } finally {
      setBusy(null);
    }
  };

  const handleError = (err: unknown, fallback: string) => {
    if (err instanceof BffError && err.status === 401) {
      push("error", "Sign in to continue.");
    } else {
      push("error", err instanceof Error ? err.message : fallback);
    }
  };

  return (
    <div className="space-y-6">
      <section className="grid lg:grid-cols-2 gap-4">
        <div>
          <h2 className="font-semibold mb-2">Upload</h2>
          <Upload
            dealId={dealId}
            clientId={clientId}
            onUploaded={refreshDocs}
          />
        </div>
        <div className="space-y-3">
          <h2 className="font-semibold">Run</h2>
          <button
            onClick={() => void startDealRun()}
            disabled={busy === "run"}
            className="px-3 py-1 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
          >
            {busy === "run" ? "Starting…" : "Start run"}
          </button>
          {runId && (
            <div className="text-sm">
              <p>Run: <span className="font-mono">{runId}</span></p>
              {runLoading && <p className="text-gray-500">Checking status…</p>}
              {run && (
                <p>
                  Status:{" "}
                  <span className="font-medium">{run.status}</span>
                  {run.confidence != null && (
                    <> · confidence {(run.confidence * 100).toFixed(0)}%</>
                  )}
                </p>
              )}
            </div>
          )}
        </div>
      </section>

      <section>
        <h2 className="font-semibold mb-2">Documents</h2>
        {docs.length === 0 ? (
          <p className="text-gray-500">No documents yet.</p>
        ) : (
          <ul className="divide-y divide-gray-100 border border-gray-200 rounded">
            {docs.map((d) => (
              <li key={d.ulid ?? d.document_ulid} className="px-3 py-2 text-sm">
                <span className="font-medium">{d.filename ?? "document"}</span>{" "}
                <span className="text-gray-500">· {d.kind ?? "other"}</span>{" "}
                <span className="text-xs text-gray-400">{d.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-2">
        <h2 className="font-semibold">Output pack</h2>
        <button
          onClick={() => void buildOutputPack()}
          disabled={busy === "pack"}
          className="px-3 py-1 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
        >
          {busy === "pack" ? "Building…" : "Build pack"}
        </button>
        {pack && (
          <ul className="text-sm space-y-1">
            <li>
              <a
                href={pack.one_page_pdf_url}
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline"
              >
                One-page PDF (open in-portal)
              </a>
            </li>
            <li>
              <a
                href={pack.analysis_pack_pdf_url}
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline"
              >
                Analysis pack PDF
              </a>
            </li>
            {pack.excel_url && (
              <li>
                <a
                  href={pack.excel_url}
                  className="text-blue-600 hover:underline"
                >
                  Excel model export
                </a>
              </li>
            )}
            <li className="text-xs text-gray-500">
              template {pack.template_version} · generated {pack.generated_at}
            </li>
          </ul>
        )}
      </section>
    </div>
  );
}
