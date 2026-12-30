// Evidence drill-down panel (AGENTS_20 "Show Me Why").
//
// Click any number -> this panel shows the rule that fired (+ version +
// confidence) on top, and the actual source page rendered server-side with the
// cited region highlighted below. Converts "AI tool" into "junior analyst whose
// work I can check".
import { useEffect, useState } from "react";
import {
  BffError,
  fetchEvidencePagePng,
  getEvidence,
  type Evidence,
} from "../lib/bff";

interface Props {
  adjustmentId: string;
  dealId: string;
  onClose?: () => void;
}

export function EvidencePanel({ adjustmentId, dealId, onClose }: Props) {
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [pageSrc, setPageSrc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    setLoading(true);
    getEvidence(adjustmentId, dealId)
      .then((e) => {
        if (live) {
          setEvidence(e);
          setError(null);
        }
      })
      .catch((err) => {
        if (!live) return;
        setError(
          err instanceof BffError && err.status === 401
            ? "Sign in to view evidence."
            : err instanceof Error
              ? err.message
              : "Failed to load evidence",
        );
      })
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [adjustmentId, dealId]);

  // The first citation that actually locates a page (a bare document-level ref
  // has page=null and can sort first, so don't just take source_refs[0]).
  const primary = evidence?.source_refs?.find((r) => r.page != null);

  // Fetch the source-page PNG WITH the bearer token (a plain <img src> can't
  // send it, so the image would 401). Render the returned object URL; revoke it
  // on change/unmount to avoid leaking blobs.
  useEffect(() => {
    if (!primary || primary.page == null) {
      setPageSrc(null);
      return;
    }
    let objectUrl: string | null = null;
    let live = true;
    fetchEvidencePagePng(primary.document_id, primary.page, dealId, adjustmentId)
      .then((url) => {
        if (live) {
          objectUrl = url;
          setPageSrc(url);
        } else {
          URL.revokeObjectURL(url);
        }
      })
      .catch(() => live && setPageSrc(null));
    return () => {
      live = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [primary?.document_id, primary?.page, dealId, adjustmentId]);

  return (
    <aside className="evidence-panel" aria-label="Evidence">
      <header className="evidence-panel__head">
        <h3>Why this number</h3>
        {onClose && (
          <button type="button" onClick={onClose} aria-label="Close evidence">
            ×
          </button>
        )}
      </header>

      {loading && <p>Loading evidence…</p>}
      {error && <p role="alert">{error}</p>}

      {evidence && !loading && (
        <>
          <dl className="evidence-panel__rule">
            <dt>Check applied</dt>
            <dd title={evidence.rule_id ?? undefined}>{evidence.rule_id ? evidence.rule_id.replace(/^cfi\./, "").replace(/[._]/g, " ") : "—"}</dd>
            <dt>Version</dt>
            <dd>{evidence.rule_version ?? "—"}</dd>
            <dt>Confidence</dt>
            <dd>
              {evidence.confidence == null
                ? "—"
                : `${Math.round(evidence.confidence * 100)}%`}
            </dd>
          </dl>

          {evidence.source_refs.length === 0 && (
            <p className="evidence-panel__empty">
              No source citation is available for this number.
            </p>
          )}

          {primary?.quote && (
            <blockquote className="evidence-panel__quote">“{primary.quote}”</blockquote>
          )}

          {primary?.page != null && pageSrc && (
            <figure className="evidence-panel__page">
              <img
                src={pageSrc}
                alt={`Source document ${primary.document_id}, page ${primary.page}`}
              />
              <figcaption>
                [{primary.document_id} p.{primary.page}]
              </figcaption>
            </figure>
          )}
        </>
      )}
    </aside>
  );
}
