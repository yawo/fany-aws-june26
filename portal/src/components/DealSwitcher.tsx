import { useEffect, useRef, useState } from "react";
import { dashboardPipeline, dashboardRecent, type ActiveDeal } from "../lib/bff";

interface Props {
  activeDeal: ActiveDeal | null;
  onSelect: (deal: ActiveDeal) => void;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

// ponytail: cached at module scope so re-opening the palette within the same
// session reuses the pipeline/recent lists instead of refetching every ⌘K.
// Upgrade to a shared query cache (react-query etc.) if the dashboard and
// switcher need to invalidate each other's data.
let dealDirectoryCache: ActiveDeal[] | null = null;

function loadDealDirectory(): Promise<ActiveDeal[]> {
  if (dealDirectoryCache) return Promise.resolve(dealDirectoryCache);
  return Promise.all([dashboardPipeline(), dashboardRecent(20)])
    .then(([pipeline, recent]) => {
      const byId = new Map<string, ActiveDeal>();
      for (const col of pipeline.columns) {
        for (const d of col.deals) {
          byId.set(d.deal_id, { deal_id: d.deal_id, company: d.company, status: col.status, ebitda_delta_pct: d.ebitda_delta_pct });
        }
      }
      for (const a of recent.analyses) {
        if (!byId.has(a.deal_id)) {
          byId.set(a.deal_id, { deal_id: a.deal_id, company: a.company, status: "completed" });
        }
      }
      dealDirectoryCache = Array.from(byId.values());
      return dealDirectoryCache;
    });
}

export function DealSwitcher({ activeDeal, onSelect, open, onOpenChange }: Props) {
  const setOpen = onOpenChange;
  const [query, setQuery] = useState("");
  const [deals, setDeals] = useState<ActiveDeal[] | null>(dealDirectoryCache);
  const [ulid, setUlid] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open || dealDirectoryCache) return;
    loadDealDirectory()
      .then(setDeals)
      .catch(() => setDeals([]));
  }, [open]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      } else if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const close = () => { setOpen(false); setQuery(""); setUlid(""); };

  const select = (deal: ActiveDeal) => {
    onSelect(deal);
    close();
  };

  const filtered = (deals ?? []).filter((d) => d.company.toLowerCase().includes(query.toLowerCase()));

  return (
    <>
      <button
        className="fany-deal-switcher"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        title="Switch deal"
      >
        {activeDeal ? (
          <>
            <strong>{activeDeal.company}</strong>
            <span className="fany-badge fany-badge--info">{activeDeal.status}</span>
          </>
        ) : (
          <span className="fany-deal-switcher__placeholder">Select a deal…</span>
        )}
        <kbd>⌘K</kbd>
      </button>

      {open && (
        <div className="fany-modal-overlay" onClick={close}>
          <div
            className="fany-deal-palette"
            role="dialog"
            aria-modal="true"
            aria-label="Switch deal"
            onClick={(e) => e.stopPropagation()}
          >
            <input
              ref={inputRef}
              className="fany-input"
              placeholder="Search deals by company…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && close()}
            />
            <div className="fany-deal-palette__list">
              {deals === null && <div className="fany-deal-palette__hint">Loading deals…</div>}
              {deals !== null && filtered.length === 0 && (
                <div className="fany-deal-palette__hint">No deals match &ldquo;{query}&rdquo;.</div>
              )}
              {filtered.map((d) => (
                <button key={d.deal_id} className="fany-deal-palette__item" onClick={() => select(d)}>
                  <span>{d.company}</span>
                  <span className="fany-badge fany-badge--neutral">{d.status}</span>
                </button>
              ))}
            </div>
            <div className="fany-deal-palette__fallback">
              <label className="fany-label" htmlFor="deal-ulid-fallback">Or open by deal ULID</label>
              <div style={{ display: "flex", gap: "0.5rem" }}>
                <input
                  id="deal-ulid-fallback"
                  className="fany-input fany-input--mono"
                  placeholder="01J0DEAL000000000000000001"
                  value={ulid}
                  onChange={(e) => setUlid(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && ulid.trim() && select({ deal_id: ulid.trim(), company: ulid.trim(), status: "unknown" })}
                />
                <button
                  className="fany-btn fany-btn--secondary"
                  disabled={!ulid.trim()}
                  onClick={() => select({ deal_id: ulid.trim(), company: ulid.trim(), status: "unknown" })}
                >
                  Open
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
