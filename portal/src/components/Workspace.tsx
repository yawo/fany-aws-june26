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
import { FlagBoard } from "./FlagBoard";
import { BridgePanel } from "./BridgePanel";
import { StageTracker } from "./StageTracker";
import { DealQA } from "./DealQA";
import { EvidencePanel } from "./EvidencePanel";
import { DiligencePanel } from "./DiligencePanel";
import { ShareManager } from "./ShareManager";
import { fetchEvidencePagePng, downloadMeetingPack } from "../lib/bff";
import { confidenceBand } from "../lib/format";

interface Props {
  dealId: string;
  clientId: string;
}

export function Workspace({ dealId, clientId }: Props) {
  const [docs, setDocs] = useState<DocumentRef[]>([]);
  const [runId, setRunId] = useState<string | null>(null);
  const [pack, setPack] = useState<OutputBundle | null>(null);
  const [busy, setBusy] = useState<"run" | "pack" | null>(null);
  // AGENTS_20: which flag/adjustment's evidence drawer is open.
  const [evidenceId, setEvidenceId] = useState<string | null>(null);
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
    <div className="fany-stack fany-stack--loose">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(18rem, 1fr))", gap: "1rem" }}>
        <div className="fany-card">
          <h2 className="fany-section-title" style={{ marginBottom: "0.75rem" }}>Upload</h2>
          <Upload dealId={dealId} clientId={clientId} onUploaded={refreshDocs} />
        </div>
        <div className="fany-card fany-stack">
          <h2 className="fany-section-title">Run Analysis</h2>
          <button
            onClick={() => void startDealRun()}
            disabled={busy === "run"}
            className="fany-btn fany-btn--primary"
            style={{ alignSelf: "flex-start" }}
          >
            {busy === "run" ? "Starting…" : "Start run"}
          </button>
          {runId && (
            <div style={{ fontSize: "0.82rem" }}>
              <p style={{ margin: 0 }}>Run: <code style={{ fontFamily: "var(--font-mono)", fontSize: "0.78rem" }}>{runId}</code></p>
              {runLoading && <p style={{ margin: "0.25rem 0", color: "var(--text-tertiary)" }}>Checking status…</p>}
              {run && (
                <p style={{ margin: "0.25rem 0" }}>
                  Status: <strong>{run.status}</strong>
                  {run.confidence != null && <> · confidence {confidenceBand(run.confidence)}</>}
                </p>
              )}
              <StageTracker dealId={dealId} runId={runId} onSelectFlag={setEvidenceId} />
            </div>
          )}
        </div>
      </div>

      <div>
        <h2 className="fany-section-title" style={{ marginBottom: "0.75rem" }}>Documents</h2>
        {docs.length === 0 ? (
          <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>No documents yet.</p>
        ) : (
          <div className="fany-list">
            {docs.map((d) => (
              <div key={d.ulid ?? d.document_ulid} className="fany-list__item">
                <span style={{ fontWeight: 600, fontSize: "0.85rem" }}>{d.filename ?? "document"}</span>
                <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
                  <span className="fany-badge fany-badge--neutral">{d.kind ?? "other"}</span>
                  {d.status && <span style={{ fontSize: "0.72rem", color: "var(--text-tertiary)" }}>{d.status}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="fany-card fany-stack">
        <h2 className="fany-section-title">Diligence</h2>
        <DiligencePanel dealId={dealId} runId={runId} />
        <div className="workspace__diligence">
          <div className="workspace__diligence-main">
            <h3 className="fany-section-title">EBITDA bridge</h3>
            <BridgePanel dealId={dealId} onSelectAdjustment={setEvidenceId} />
            <h3 className="fany-section-title">Flags</h3>
            <FlagBoard dealId={dealId} onSelectFlag={setEvidenceId} />
            <h3 className="fany-section-title">Ask the data room</h3>
            <DealQA
              dealId={dealId}
              onCite={(documentId, page) => {
                // Open the source page in a new tab. A plain navigation can't
                // carry the bearer token, so fetch the PNG with auth and open
                // the resulting object URL instead.
                void fetchEvidencePagePng(documentId, page, dealId)
                  .then((url) => window.open(url, "_blank", "noreferrer"))
                  .catch(() => push("error", "Could not load source page"));
              }}
            />
          </div>
          {evidenceId && (
            <EvidencePanel
              adjustmentId={evidenceId}
              dealId={dealId}
              onClose={() => setEvidenceId(null)}
            />
          )}
        </div>
      </div>

      <div className="fany-card fany-stack">
        <h2 className="fany-section-title">Output Pack</h2>
        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button
            onClick={() => void buildOutputPack()}
            disabled={busy === "pack"}
            className="fany-btn fany-btn--primary"
          >
            {busy === "pack" ? "Building…" : "Build pack"}
          </button>
          <button
            onClick={() =>
              void downloadMeetingPack(dealId).catch((err) =>
                handleError(err, "Could not build meeting pack"),
              )
            }
            className="fany-btn"
          >
            Generate meeting pack
          </button>
        </div>
        {pack && (
          <div className="fany-stack fany-stack--tight" style={{ fontSize: "0.82rem" }}>
            <a href={pack.one_page_pdf_url} target="_blank" rel="noreferrer" className="fany-link">
              One-page PDF ↗
            </a>
            <a href={pack.analysis_pack_pdf_url} target="_blank" rel="noreferrer" className="fany-link">
              Analysis pack PDF ↗
            </a>
            {pack.excel_url && (
              <a href={pack.excel_url} className="fany-link">Excel model export ↗</a>
            )}
            <span style={{ fontSize: "0.72rem", color: "var(--text-tertiary)" }}>
              template {pack.template_version} · generated {pack.generated_at}
            </span>
          </div>
        )}
      </div>

      <div className="fany-card fany-stack">
        <h2 className="fany-section-title">Share links</h2>
        <ShareManager dealId={dealId} />
      </div>
    </div>
  );
}
