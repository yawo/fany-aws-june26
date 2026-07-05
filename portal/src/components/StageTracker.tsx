// Pipeline stage tracker (AGENTS_23 living deal: "no more black box").
//
// Polls the run's progress snapshot and shows how far the pipeline has
// advanced (n-of-m stages) plus any PRELIMINARY flags surfaced before the run
// completes. Anchored to the same evidence click-through as the flag board.
import { usePolling } from "../hooks/usePolling";
import { getRunProgress, type RunProgress } from "../lib/bff";

// ponytail: labels for the six canonical stages; unknown stages fall through
// to their raw name.
const STAGE_LABELS: Record<string, string> = {
  ingested: "Ingested",
  extracted: "Extracted",
  linked: "Linked",
  agents: "Analysing",
  outputs: "Outputs",
  completed: "Complete",
};

interface Props {
  dealId: string;
  runId: string;
  onSelectFlag?: (flagId: string) => void;
}

export function StageTracker({ dealId, runId, onSelectFlag }: Props) {
  const { data } = usePolling<RunProgress>(
    () => getRunProgress(dealId, runId),
    // Stop hammering once complete: the poll keeps running but the snapshot is
    // stable, so a slow 2s cadence is fine.
    2000,
    [dealId, runId],
  );

  if (!data) return null;

  const pct = data.stages_total > 0 ? Math.round((data.stages_done / data.stages_total) * 100) : 0;

  return (
    <div className="stage-tracker" aria-label="Pipeline progress">
      <div className="stage-tracker__bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="stage-tracker__fill" style={{ width: `${pct}%` }} />
      </div>
      <p style={{ margin: "0.25rem 0", fontSize: "0.8rem" }}>
        {data.current_stage ? STAGE_LABELS[data.current_stage] ?? data.current_stage : "Starting…"}
        {" · "}
        {data.stages_done}/{data.stages_total} stages
        {data.complete && " · done"}
      </p>
      {data.preliminary_flags.length > 0 && (
        <div className="stage-tracker__prelim">
          <h4 className="fany-section-title" style={{ fontSize: "0.8rem" }}>
            {data.complete ? "Flags" : "Preliminary flags"}
          </h4>
          <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {data.preliminary_flags.map((flag, i) => {
              const id = typeof flag.flag_id === "string" ? flag.flag_id : undefined;
              const label = typeof flag.title === "string" ? flag.title : (id ?? `flag ${i + 1}`);
              const clickable = id != null && onSelectFlag != null;
              return (
                <li key={id ?? i} style={{ fontSize: "0.8rem", padding: "0.15rem 0" }}>
                  {!data.complete && (
                    <span className="fany-badge fany-badge--warn" style={{ marginRight: "0.4rem" }}>
                      {flag.status}
                    </span>
                  )}
                  {clickable ? (
                    <button
                      type="button"
                      className="fany-link"
                      onClick={() => onSelectFlag?.(id as string)}
                      style={{ background: "none", border: "none", padding: 0, cursor: "pointer" }}
                    >
                      {label}
                    </button>
                  ) : (
                    label
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
