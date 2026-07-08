// Portfolio monitoring (AGENTS_27): the ARR product. Companies × quarters grid
// with an adjusted-EBITDA sparkline, recurring "one-off" drift flags, and the
// monthly monitoring bill (EUR 800/company-month) — the last mile from deal
// tool to subscription.
import { useCallback, useEffect, useState } from "react";
import {
  BffError,
  portfolioBilling,
  portfolioCompanies,
  registerPortfolioCompany,
  type PortfolioBilling,
  type PortfolioCompany,
  type PortfolioSparklinePoint,
} from "../lib/bff";
import { useToast } from "../hooks/useToast";

function eur(cents: number): string {
  return (cents / 100).toLocaleString("en", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 0,
  });
}

// Tiny inline sparkline: adjusted EBITDA per quarter, oldest→newest.
function Sparkline({ points }: { points: PortfolioSparklinePoint[] }) {
  if (points.length < 2) return <span style={{ color: "var(--text-tertiary)" }}>—</span>;
  const values = points.map((p) => p.adjusted_ebitda);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const w = 80;
  const h = 24;
  const step = w / (values.length - 1);
  const coords = values.map((v, i) => `${i * step},${h - ((v - min) / span) * h}`).join(" ");
  const rising = values[values.length - 1] >= values[0];
  return (
    <svg width={w} height={h} role="img" aria-label={`EBITDA trend across ${points.length} quarters`}>
      <polyline
        points={coords}
        fill="none"
        stroke={rising ? "var(--text-success, #16a34a)" : "var(--text-danger, #dc2626)"}
        strokeWidth="1.5"
      />
    </svg>
  );
}

export function Portfolio() {
  const [companies, setCompanies] = useState<PortfolioCompany[]>([]);
  const [billing, setBilling] = useState<PortfolioBilling | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const { push } = useToast();

  const load = useCallback(async () => {
    try {
      const [grid, bill] = await Promise.all([portfolioCompanies(), portfolioBilling()]);
      setCompanies(grid.companies);
      setBilling(bill);
      setError(null);
    } catch (err) {
      setError(
        err instanceof BffError && err.status === 401
          ? "Sign in to view the portfolio."
          : err instanceof Error
            ? err.message
            : "Failed to load portfolio",
      );
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function register() {
    if (!name.trim()) {
      push("error", "Company name is required");
      return;
    }
    setBusy(true);
    try {
      await registerPortfolioCompany(name.trim());
      push("success", "Company added to portfolio");
      setName("");
      await load();
    } catch (err) {
      push("error", err instanceof Error ? err.message : "Could not add company");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <p role="alert">{error}</p>;

  return (
    <div className="portfolio" aria-label="Portfolio monitoring">
      {billing && (
        <div
          className="fany-deal-context"
          style={{ marginBottom: "1.25rem" }}
          aria-label="Monitoring bill"
        >
          <span className="fany-deal-context__label">Monitoring</span>
          <span className="fany-deal-context__company">
            {billing.active_companies} {billing.active_companies === 1 ? "company" : "companies"}
          </span>
          <span className="fany-badge fany-badge--info">{eur(billing.charge_cents)}/mo</span>
          <span style={{ color: "var(--text-tertiary)", fontSize: "0.78rem" }}>
            {eur(billing.charge_cents * 12)}/yr ARR
          </span>
        </div>
      )}

      <div className="portfolio__add" style={{ display: "flex", gap: "0.5rem", marginBottom: "1rem" }}>
        <input
          aria-label="Company name"
          placeholder="Add a portfolio company…"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void register()}
        />
        <button className="fany-btn fany-btn--primary" type="button" disabled={busy} onClick={() => void register()}>
          Add company
        </button>
      </div>

      {companies.length === 0 ? (
        <p style={{ color: "var(--text-tertiary)", fontSize: "0.85rem" }}>
          No portfolio companies yet. Add one, then upload its quarterly statements to start monitoring.
        </p>
      ) : (
        <table className="portfolio__table" style={{ width: "100%" }}>
          <thead>
            <tr>
              <th>Company</th>
              <th>Status</th>
              <th>Adj. EBITDA trend</th>
              <th>Drift flags</th>
            </tr>
          </thead>
          <tbody>
            {companies.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>
                  <span className="fany-badge fany-badge--neutral">{c.status}</span>
                </td>
                <td>
                  <Sparkline points={c.sparkline} />
                </td>
                <td>
                  {c.drift_flags.length === 0 ? (
                    <span style={{ color: "var(--text-tertiary)" }}>—</span>
                  ) : (
                    c.drift_flags.map((f) => (
                      <span
                        key={f.identity}
                        className={`fany-badge fany-badge--${f.materiality === "high" ? "danger" : "warning"}`}
                        title={`${f.rationale} — recurred in ${f.quarters} quarters`}
                        style={{ marginRight: "0.35rem" }}
                      >
                        recurring one-off ×{f.quarters}
                      </span>
                    ))
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
