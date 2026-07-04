// Evidence drill-down panel (AGENTS_20 "Show Me Why").
//
// Click any number -> this panel shows the rule that fired (+ version +
// confidence) on top, and the actual source page rendered server-side with the
// cited region highlighted below. Converts "AI tool" into "junior analyst whose
// work I can check".
import { useEffect, useState } from "react";
import {
  BffError,
  evidencePageUrl,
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

  const primary = evidence?.source_refs?.[0];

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
            <dt>Rule</dt>
            <dd>{evidence.rule_id ?? "—"}</dd>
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

          {primary?.page != null && (
            <figure className="evidence-panel__page">
              <img
                src={evidencePageUrl(
                  primary.document_id,
                  primary.page,
                  dealId,
                  adjustmentId,
                )}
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
