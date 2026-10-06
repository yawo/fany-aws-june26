// Flag lifecycle board (AGENTS_22 "From Flags to Fieldwork").
//
// Columns = status. Move a flag open -> assigned -> in_review -> resolved. A
// rejected/confirmed resolution feeds the rules feedback loop (server-side).
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  getFlagBoard,
  setFlagStatus,
  type FlagState,
  type RejectionReason,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

interface Props {
  dealId: string;
  /** Open the evidence drill-down for a flag (AGENTS_20 "click → why"). */
  onSelectFlag?: (flagId: string) => void;
}

const COLUMNS: { key: string; label: string }[] = [
  { key: "open", label: "Open" },
  { key: "assigned", label: "Assigned" },
  { key: "in_review", label: "In review" },
  { key: "resolved_confirmed", label: "Confirmed" },
  { key: "resolved_rejected", label: "Rejected" },
  { key: "resolved_priced_in", label: "Priced in" },
];

export function FlagBoard({ dealId, onSelectFlag }: Props) {
  const [flags, setFlags] = useState<FlagState[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  // AGENTS_22/04: the resolution note is the "why" a rejection becomes a useful
  // training example for the rules feedback loop. Captured per flag card.
  const [notes, setNotes] = useState<Record<string, string>>({});
  const { push } = useToast();

  const load = useCallback(async () => {
    try {
      const body = await getFlagBoard(dealId);
      setFlags(body.flags);
      setError(null);
    } catch (err) {
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to view flags."
          : err instanceof Error
            ? err.message
            : "Failed to load flags",
      );
    }
  }, [dealId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function move(flag: FlagState, status: string, rejectionReason?: RejectionReason) {
    setBusy(flag.flag_id);
    const note = notes[flag.flag_id]?.trim();
    try {
      await setFlagStatus(dealId, flag.flag_id, {
        status,
        ...(note ? { resolution_note: note } : {}),
        ...(rejectionReason ? { rejection_reason: rejectionReason } : {}),
      });
      push("success", `Flag → ${status}`);
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(null);
    }
  }

  if (error) return <p role="alert">{error}</p>;

  return (
    <div className="flag-board" aria-label="Flag board">
      {COLUMNS.map((col) => {
        const items = flags.filter((f) => f.status === col.key);
        return (
          <div key={col.key} className="flag-board__col">
            <h4>
              {col.label} <span>({items.length})</span>
            </h4>
            {items.map((f) => (
              <div key={f.flag_id} className="flag-board__card">
                <button
                  type="button"
                  className="flag-board__id"
                  onClick={() => onSelectFlag?.(f.flag_id)}
                  disabled={!onSelectFlag}
                  title="Show me why"
                >
                  {f.flag_id}
                </button>
                {f.assignee && <p className="flag-board__assignee">{f.assignee}</p>}
                {f.resolution_note && (
                  <p className="flag-board__note">{f.resolution_note}</p>
                )}
                {!col.key.startsWith("resolved") && (
                  <input
                    type="text"
                    className="flag-board__note-input"
                    placeholder="Resolution note (why)…"
                    aria-label={`Resolution note for ${f.flag_id}`}
                    value={notes[f.flag_id] ?? ""}
                    onChange={(e) =>
                      setNotes((n) => ({ ...n, [f.flag_id]: e.target.value }))
                    }
                  />
                )}
                <div className="flag-board__actions">
                  {col.key === "open" && (
                    <button
                      type="button"
                      disabled={busy === f.flag_id}
                      onClick={() => move(f, "assigned")}
                    >
                      Assign
                    </button>
                  )}
                  {!col.key.startsWith("resolved") && (
                    <>
                      <button
                        type="button"
                        disabled={busy === f.flag_id}
                        onClick={() => move(f, "resolved_confirmed")}
                      >
                        Confirm
                      </button>
                      <button
                        type="button"
                        disabled={busy === f.flag_id}
                        title="The input was extracted wrongly; does not retune the rules."
                        onClick={() => move(f, "resolved_rejected", "extraction_error")}
                      >
                        Reject: misread
                      </button>
                      <button
                        type="button"
                        disabled={busy === f.flag_id}
                        title="The input is right; the conclusion is wrong."
                        onClick={() => move(f, "resolved_rejected", "judgment_disagreement")}
                      >
                        Reject: disagree
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        );
      })}
    </div>
  );
}
