import { useEffect, useState } from "react";
import {
  getDocumentExtraction,
  listDocuments,
  type DocumentRef,
  type ExtractionPayload,
} from "../lib/bff";
import { Markdown } from "./Markdown";
import TechCode from "./TechCode";
import { docKindLabel, statusLabel } from "../lib/labels";

function docId(d: DocumentRef): string {
  return d.ulid ?? d.document_ulid ?? "";
}

const humanize = statusLabel;

function blockText(b: unknown): string {
  if (typeof b === "string") return b;
  if (b && typeof b === "object" && "text" in b)
    return String((b as { text?: unknown }).text ?? "");
  return "";
}

function DocumentDetail({
  doc,
  dealId,
}: {
  doc: DocumentRef;
  dealId: string;
}) {
  const [payload, setPayload] = useState<ExtractionPayload | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "none">("loading");

  useEffect(() => {
    let cancelled = false;
    setState("loading");
    getDocumentExtraction(docId(doc), dealId)
      .then((p) => {
        if (cancelled) return;
        setPayload(p);
        setState("ready");
      })
      .catch(() => {
        if (!cancelled) setState("none");
      });
    return () => {
      cancelled = true;
    };
  }, [doc, dealId]);

  const blocks = (payload?.text_blocks ?? []).map(blockText).filter(Boolean);
  const tables = payload?.tables ?? [];
  const markdown =
    payload?.markdown?.trim() ||
    [
      ...blocks,
      ...tables.map((t) => {
        const rows =
          t && typeof t === "object" && "rows" in t
            ? ((t as { rows?: string[][] }).rows ?? [])
            : [];
        if (!rows.length) return "";
        const [head, ...rest] = rows;
        return [
          `| ${head.join(" | ")} |`,
          `| ${head.map(() => "---").join(" | ")} |`,
          ...rest.map((r) => `| ${r.join(" | ")} |`),
        ].join("\n");
      }),
    ]
      .filter(Boolean)
      .join("\n\n");

  return (
    <div className="doc-detail">
      <dl className="doc-detail__meta">
        <div><dt>Document type</dt><dd>{docKindLabel(doc.effective_kind ?? doc.kind)}<TechCode code={doc.effective_kind ?? doc.kind} /></dd></div>
        <div><dt>Status</dt><dd>{humanize(doc.lifecycle_status ?? doc.status ?? "—")}</dd></div>
        <div>
          <dt>Classification</dt>
          <dd>
            {doc.classification_confidence != null
              ? `${Math.round(doc.classification_confidence * 100)}%`
              : "—"}
            {doc.classification_via ? ` · identified by ${doc.classification_via === "rule" ? "document rules" : doc.classification_via === "llm" ? "AI reading" : "fallback"}` : ""}
          </dd>
        </div>
        {doc.entity_name && <div><dt>Entity</dt><dd>{doc.entity_name}</dd></div>}
        {doc.period && <div><dt>Period</dt><dd>{doc.period}</dd></div>}
      </dl>
      {state === "loading" && (
        <p className="doc-detail__hint" aria-busy="true">Loading extraction…</p>
      )}
      {state === "none" && (
        <p className="doc-detail__hint">
          Not read yet — this document has not been analysed, or reading it produced nothing usable.
        </p>
      )}
      {state === "ready" && (
        <>
          <p className="doc-detail__hint">
            Read as {blocks.length} text section{blocks.length === 1 ? "" : "s"}{tables.length ? ` and ${tables.length} table${tables.length === 1 ? "" : "s"}` : ""} — financial tables are shown as tables below.
          </p>
          {markdown ? (
            <div className="doc-detail__md">
              <Markdown source={markdown} />
            </div>
          ) : (
            <p className="doc-detail__hint">Extraction produced no readable content.</p>
          )}
        </>
      )}
    </div>
  );
}

export function DocumentList({
  dealId,
  refreshKey,
}: {
  dealId: string;
  refreshKey: number;
}) {
  const [docs, setDocs] = useState<DocumentRef[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    listDocuments(dealId)
      .then((body) => {
        if (!cancelled) setDocs(body.documents);
      })
      .catch((err) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : "Failed to load documents");
      });
    return () => {
      cancelled = true;
    };
  }, [dealId, refreshKey]);

  if (error) return <p role="alert">{error}</p>;
  if (docs === null)
    return (
      <p className="doc-detail__hint" aria-busy="true">Loading documents…</p>
    );
  if (docs.length === 0)
    return (
      <div className="fany-empty">
        <p className="fany-empty__text">
          No documents yet. Upload the annual report, audit opinion and
          interim accounts to start the diligence.
        </p>
      </div>
    );

  return (
    <div className="fany-list">
      {docs.map((d) => {
        const id = docId(d);
        const open = openId === id;
        return (
          <div key={id} className="doc-row">
            <button
              type="button"
              className="doc-row__head"
              aria-expanded={open}
              onClick={() => setOpenId(open ? null : id)}
            >
              <span className="doc-row__name">{d.filename ?? "document"}</span>
              <span className="fany-badge fany-badge--neutral">
                {docKindLabel(d.effective_kind ?? d.kind)}<TechCode code={d.effective_kind ?? d.kind} />
              </span>
              <span className="doc-row__status">
                {humanize(d.lifecycle_status ?? d.status ?? "")}<TechCode code={d.lifecycle_status ?? d.status} />
              </span>
              <span aria-hidden="true">{open ? "▾" : "▸"}</span>
            </button>
            {open && <DocumentDetail doc={d} dealId={dealId} />}
          </div>
        );
      })}
    </div>
  );
}
