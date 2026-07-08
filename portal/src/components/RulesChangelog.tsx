// Client-facing rules changelog (AGENTS_29.3): the trust chip. "Rules engine
// v1.4 — refined from 23 practitioner validations, 4 from your fund." Moat 2's
// transparency mechanic — makes the feedback loop feel collaborative, not
// extractive. Degrades to nothing if the rules service is unreachable.
import { useEffect, useState } from "react";
import { rulesChangelog, type RulesChangelog as Changelog } from "../lib/bff";

export function RulesChangelog() {
  const [log, setLog] = useState<Changelog | null>(null);

  useEffect(() => {
    void rulesChangelog()
      .then(setLog)
      .catch(() => setLog(null)); // silent — a trust chip is never an error
  }, []);

  if (!log || log.total_validations === 0) return null;

  return (
    <div className="fany-deal-context" aria-label="Rules changelog">
      <span className="fany-deal-context__label">Rules engine</span>
      {log.release_version && (
        <span className="fany-badge fany-badge--info">v{log.release_version}</span>
      )}
      <span style={{ color: "var(--text-secondary)", fontSize: "0.82rem" }}>
        refined from {log.total_validations.toLocaleString()} practitioner{" "}
        {log.total_validations === 1 ? "validation" : "validations"}
        {log.your_validations > 0 && (
          <>
            {" — "}
            <strong>{log.your_validations} from your fund</strong>
          </>
        )}
      </span>
    </div>
  );
}
