// Red-flags view (AGENTS_10): ranked list with verification steps + a
// confirm/reject/modify feedback action -> AGENTS_08 /feedback.
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  flags as fetchFlags,
  submitFeedback,
  type FlagRow,
  type RejectionReason,
} from "../lib/bff";
import { confidenceBand } from "../lib/format";
import TechCode from "./TechCode";
import { categoryInfo, categoryLabel, cleanMessage } from "../lib/labels";
import { useToast } from "../hooks/useToast";

interface Props {
  dealId: string;
  analystId: string;
}

export function RedFlags({ dealId, analystId }: Props) {
  const [rows, setRows] = useState<FlagRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // Modify editor: which flag is being modified + the draft JSON payload the
  // analyst is editing (decision=modified requires modified_payload).
  const [editing, setEditing] = useState<string | null>(null);
  const [draftPayload, setDraftPayload] = useState("");
  const { push } = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await fetchFlags(dealId);
      setRows(body.flags);
      setError(null);
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        setError("Sign in to view flags.");
      } else {
        setError(err instanceof Error ? err.message : "Failed to load flags");
      }
    } finally {
      setLoading(false);
    }
  }, [dealId]);

  useEffect(() => {
    void load();
  }, [load]);

  const decide = async (
    flag: FlagRow,
    decision: "confirmed" | "rejected" | "modified",
    rejectionReason?: RejectionReason,
  ) => {
    const flagKey = flag.ulid ?? flag.rule_id ?? "";
    const key = flagKey + decision + (rejectionReason ?? "");
    if (decision === "modified" && editing !== flagKey) {
      // Open the modify editor seeded with the flag's existing extra payload.
      setEditing(flagKey);
      setDraftPayload(JSON.stringify(flag.extra ?? {}, null, 2));
      return;
    }
    let modifiedPayload: Record<string, unknown> | undefined;
    if (decision === "modified") {
      try {
        const parsed = JSON.parse(draftPayload || "{}");
        if (typeof parsed !== "object" || Array.isArray(parsed) || parsed === null) {
          throw new Error("modified_payload must be a JSON object");
        }
        modifiedPayload = parsed as Record<string, unknown>;
      } catch (err) {
        push("error", err instanceof Error ? err.message : "Invalid JSON payload");
        return;
      }
      if (Object.keys(modifiedPayload).length === 0) {
        push("error", "modified_payload cannot be empty");
        return;
      }
    }
    setBusy(key);
    try {
      await submitFeedback({
        target_ulid: flag.ulid ?? "",
        decision,
        reason:
          decision === "confirmed"
            ? "Analyst confirmed the flag."
            : decision === "rejected"
              ? rejectionReason === "extraction_error"
                ? "Analyst rejected the flag: the input was misread."
                : "Analyst rejected the flag: disagrees with the judgment."
              : "Analyst modified the flag.",
        analyst_id: analystId,
        deal_id: dealId,
        rule_id: flag.rule_id,
        ...(rejectionReason ? { rejection_reason: rejectionReason } : {}),
        ...(modifiedPayload ? { modified_payload: modifiedPayload } : {}),
      });
      push("success", `Flag ${decision}`);
      setEditing(null);
      setDraftPayload("");
      void load();
    } catch (err) {
      if (err instanceof BffError && err.status === 401) {
        push("error", "Sign in to submit feedback.");
      } else {
        push("error", err instanceof Error ? err.message : "Feedback failed");
      }
    } finally {
      setBusy(null);
    }
  };

  if (loading) return <p className="text-gray-500">Loading flags…</p>;
  if (error) return <p className="text-red-600">{error}</p>;
  if (!rows.length)
    return <p className="text-gray-500">No red flags recorded for this deal.</p>;

  return (
    <section aria-label="Red flags" className="space-y-3">
      <h2 className="font-semibold">Red flags</h2>
      <ul className="space-y-3">
        {rows.map((flag, i) => {
          const flagKey = flag.ulid ?? flag.rule_id ?? `flag-${i}`;
          return (
            <li
              key={flagKey}
              className="border border-gray-200 rounded p-3 space-y-1"
            >
              <div className="flex items-center justify-between">
                <span className="font-medium">
                  {flag.category ? categoryLabel(flag.category) : "Point to verify"}<TechCode code={flag.category ?? flag.rule_id} />
                </span>
                {flag.materiality && (
                  <span className="text-xs px-2 py-0.5 rounded bg-red-100 text-red-800">
                    {flag.materiality === "material" ? "Material" : cleanMessage(flag.materiality)}
                  </span>
                )}
              </div>
              {flag.confidence != null && (
                <p className="text-xs text-gray-500">
                  confidence {confidenceBand(flag.confidence)}
                </p>
              )}
              {flag.category && <p className="text-sm text-gray-600"><strong>Why it matters:</strong> {categoryInfo(flag.category).why}</p>}
              <p className="text-sm text-gray-600">
                <strong>Next step:</strong>{" "}
                {typeof flag.extra === "object" && flag.extra
                  ? cleanMessage(String(
                      (flag.extra as Record<string, unknown>).recommended_verification ??
                        (flag.category ? categoryInfo(flag.category).next : "Verify against source documents."),
                    ))
                  : "Verify against source documents."}
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  disabled={busy === flagKey + "confirmed"}
                  onClick={() => void decide(flag, "confirmed")}
                  className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50 disabled:opacity-50"
                >
                  Confirm
                </button>
                {/* REVIEW_OPUS_OCT H3: a misread input must not retune the rules. */}
                <button
                  disabled={busy === flagKey + "rejectedextraction_error"}
                  onClick={() => void decide(flag, "rejected", "extraction_error")}
                  title="The numbers or text were extracted wrongly; the rule may be fine."
                  className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50 disabled:opacity-50"
                >
                  Reject: misread input
                </button>
                <button
                  disabled={busy === flagKey + "rejectedjudgment_disagreement"}
                  onClick={() => void decide(flag, "rejected", "judgment_disagreement")}
                  title="The input is right; the conclusion is wrong."
                  className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50 disabled:opacity-50"
                >
                  Reject: disagree
                </button>
                <button
                  disabled={busy === flagKey + "modified"}
                  onClick={() => void decide(flag, "modified")}
                  aria-expanded={editing === flagKey}
                  aria-controls={`modify-editor-${flagKey}`}
                  className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50 disabled:opacity-50"
                >
                  Modify
                </button>
                {editing === flagKey && (
                  <div
                    id={`modify-editor-${flagKey}`}
                    role="group"
                    aria-label="Modify flag payload"
                    className="w-full mt-2 space-y-2"
                  >
                    <label
                      htmlFor={`modify-payload-${flagKey}`}
                      className="block text-xs text-gray-600"
                    >
                      Modified payload (JSON object — sent as{" "}
                      <code>modified_payload</code> to AGENTS_08)
                    </label>
                    <textarea
                      id={`modify-payload-${flagKey}`}
                      value={draftPayload}
                      onChange={(e) => setDraftPayload(e.target.value)}
                      rows={4}
                      className="block w-full font-mono text-xs border border-gray-300 rounded px-2 py-1"
                      placeholder={'{ "materiality": "medium", "note": "..." }'}
                    />
                    <div className="flex gap-2">
                      <button
                        disabled={busy === flagKey + "modified"}
                        onClick={() => void decide(flag, "modified")}
                        className="text-xs px-2 py-1 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50"
                      >
                        {busy === flagKey + "modified" ? "Submitting…" : "Submit modification"}
                      </button>
                      <button
                        onClick={() => {
                          setEditing(null);
                          setDraftPayload("");
                        }}
                        className="text-xs px-2 py-1 border border-gray-300 rounded hover:bg-gray-50"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
