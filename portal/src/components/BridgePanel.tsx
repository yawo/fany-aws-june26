// EBITDA bridge (AGENTS_20 headline interaction: "click the €3.2M add-back").
//
// The reported→adjusted waterfall. Every adjustment step is a button that opens
// the evidence panel for that adjustment — the plan's highest-leverage click.
// Anchor steps (reported / adjusted EBITDA) are not adjustments, so they are
// plain rows.
import { useCallback, useEffect, useState } from "react";
import { BffError, getEbitdaBridge, type BridgeStep } from "../lib/bff";

interface Props {
  dealId: string;
  /** Open the evidence drill-down for an adjustment (AGENTS_20 "click → why"). */
  onSelectAdjustment?: (adjustmentId: string) => void;
}

function eur(value: number): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toLocaleString("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 })}`;
}

export function BridgePanel({ dealId, onSelectAdjustment }: Props) {
  const [steps, setSteps] = useState<BridgeStep[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const body = await getEbitdaBridge(dealId);
      setSteps(body.steps);
      setError(null);
    } catch (err) {
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to view the bridge."
          : err instanceof Error
            ? err.message
            : "Failed to load bridge",
      );
    }
  }, [dealId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <p role="alert">{error}</p>;
  if (steps.length === 0) return null;

  return (
    <div className="bridge-panel" aria-label="EBITDA bridge">
      {steps.map((step, i) => {
        const clickable = step.adjustment_id != null && onSelectAdjustment != null;
        return (
          <div key={`${step.label}-${i}`} className="bridge-panel__row">
            {clickable ? (
              <button
                type="button"
                className="bridge-panel__step"
                onClick={() => onSelectAdjustment?.(step.adjustment_id as string)}
                title="Show me why"
              >
                {step.label}
              </button>
            ) : (
              <span className="bridge-panel__step bridge-panel__step--anchor">{step.label}</span>
            )}
            {step.value !== 0 && <span className="bridge-panel__delta">{eur(step.value)}</span>}
            <span className="bridge-panel__cumulative">{eur(step.cumulative)}</span>
          </div>
        );
      })}
    </div>
  );
}
