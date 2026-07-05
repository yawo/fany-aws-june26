// Partner's Monday-morning view (AGENTS_22): open flags across all my deals,
// worst deal first. The one screen that says "where do I spend today?".
import { useCallback, useEffect, useState } from "react";
import { BffError, getOpenFlags, type OpenFlagsDeal } from "../lib/bff";

interface Props {
  onSelectDeal?: (dealId: string) => void;
}

export function OpenFlagsWidget({ onSelectDeal }: Props) {
  const [deals, setDeals] = useState<OpenFlagsDeal[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const body = await getOpenFlags();
      setDeals(body.deals);
      setTotal(body.total_open);
      setError(null);
    } catch (err) {
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to view flags."
          : err instanceof Error
            ? err.message
            : "Failed to load open flags",
      );
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (error) return <p role="alert">{error}</p>;

  return (
    <div className="fany-card open-flags" aria-label="Open flags across my deals">
      <h2 className="fany-section-title">
        Open flags <span className="fany-badge fany-badge--warning">{total}</span>
      </h2>
      {deals.length === 0 ? (
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>No open flags. 🎉</p>
      ) : (
        <ul className="open-flags__list">
          {deals.map((d) => (
            <li key={d.deal_id}>
              <button
                type="button"
                className="fany-link"
                onClick={() => onSelectDeal?.(d.deal_id)}
                disabled={!onSelectDeal}
              >
                {d.deal_id}
              </button>
              <span className="fany-badge fany-badge--neutral">{d.open_count} open</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
