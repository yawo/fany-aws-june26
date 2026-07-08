// AGENTS_27 Portfolio monitoring: grid + EBITDA sparkline + drift flags + bill.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Portfolio } from "./Portfolio";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    portfolioCompanies: vi.fn(),
    portfolioBilling: vi.fn(),
    registerPortfolioCompany: vi.fn(),
  };
});

import { portfolioBilling, portfolioCompanies, registerPortfolioCompany } from "../lib/bff";

const COMPANY = {
  id: "c1",
  fund_id: "org1",
  name: "Acme Manufacturing",
  currency: "EUR",
  status: "active",
  sparkline: [
    { period: "2026-Q1", adjusted_ebitda: 100 },
    { period: "2026-Q2", adjusted_ebitda: 120 },
  ],
  drift_flags: [
    {
      kind: "recurring_one_off",
      identity: "restructuring",
      rationale: "One-off restructuring cost",
      quarters: 3,
      periods: ["2026-Q1", "2026-Q2", "2026-Q3"],
      materiality: "high",
    },
  ],
  latest_delta: null,
};

const BILLING = { fund_id: "org1", active_companies: 12, company_months: 12, charge_cents: 960000 };

function renderPortfolio() {
  return render(
    <ToastProvider>
      <Toasts />
      <Portfolio />
    </ToastProvider>,
  );
}

describe("Portfolio", () => {
  it("shows the monitoring bill and a company with drift flags", async () => {
    (portfolioCompanies as ReturnType<typeof vi.fn>).mockResolvedValue({ fund_id: "org1", companies: [COMPANY] });
    (portfolioBilling as ReturnType<typeof vi.fn>).mockResolvedValue(BILLING);
    renderPortfolio();

    await waitFor(() => expect(screen.getByText("Acme Manufacturing")).toBeInTheDocument());
    expect(screen.getByText("12 companies")).toBeInTheDocument();
    expect(screen.getByText(/9,600.*mo/)).toBeInTheDocument(); // EUR 960,000 cents = 9,600/mo
    expect(screen.getByText(/recurring one-off ×3/)).toBeInTheDocument();
  });

  it("registers a new company", async () => {
    (portfolioCompanies as ReturnType<typeof vi.fn>).mockResolvedValue({ fund_id: "org1", companies: [] });
    (portfolioBilling as ReturnType<typeof vi.fn>).mockResolvedValue({ ...BILLING, active_companies: 0, charge_cents: 0 });
    (registerPortfolioCompany as ReturnType<typeof vi.fn>).mockResolvedValue({ ...COMPANY, name: "NewCo" });
    renderPortfolio();

    await waitFor(() => expect(screen.getByText(/no portfolio companies yet/i)).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/company name/i), { target: { value: "NewCo" } });
    fireEvent.click(screen.getByRole("button", { name: /add company/i }));

    await waitFor(() => expect(registerPortfolioCompany).toHaveBeenCalledWith("NewCo"));
  });
});
