// Admin panel (AGENTS_14): renders every section (users / organizations /
// licenses / features / audit / system) from the mocked BFF. Mirrors the
// Dashboard + Settings component tests.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../hooks/useToast";
import { Toasts } from "../Toasts";
import { AdminPanel } from "./AdminPanel";
import { adminListSso } from "../../lib/bff";

vi.mock("../../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../../lib/bff")>("../../lib/bff");
  return {
    ...actual,
    adminUsers: vi.fn(async () => ({
      users: [
        {
          id: "01HK153X000000000000000008",
          email: "admin@fany.example",
          name: "Fany Admin",
          role: "admin",
          organization_id: "01HK153X000000000000000009",
          organization_name: "Fany",
          auth_provider: "email",
          status: "active",
          last_login_at: null,
          created_at: "2026-06-28T00:00:00+00:00",
        },
      ],
      total: 1,
      page: 1,
      limit: 50,
    })),
    adminOrganizations: vi.fn(async () => ({
      organizations: [
        {
          id: "01HK153X000000000000000009",
          name: "Fany",
          license_tier: "enterprise",
          deal_credits_remaining: 50,
          deal_count: 0,
          user_count: 1,
          created_at: "2026-06-28T00:00:00+00:00",
        },
      ],
      total: 1,
    })),
    adminLicenseTiers: vi.fn(async () => ({
      tiers: [
        {
          id: "01HK153X000000000000000006",
          name: "professional",
          monthly_price_cents: 200000,
          included_deals: 10,
          overage_price_cents: 15000,
          features: {
            portfolio_monitoring: true,
            dcf_model: true,
            lbo_model: true,
            sso: false,
            max_users: 5,
          },
        },
      ],
    })),
    adminFeatures: vi.fn(async () => ({
      features: [
        {
          id: "01HK153X000000000000000001",
          name: "portfolio_monitoring",
          description: "Portfolio company monitoring and covenant tracking",
          enabled_globally: false,
          rollout_percentage: 100,
          override_count: 0,
        },
      ],
    })),
    adminAuditLogs: vi.fn(async () => ({
      logs: [
        {
          id: "01HKAUDIT000000000000000001",
          user_id: "01HK153X000000000000000008",
          user_email: "admin@fany.example",
          action: "user.invited",
          resource_type: "user",
          resource_id: "01HK153X000000000000000010",
          details: {},
          ip_address: "127.0.0.1",
          created_at: "2026-06-28T00:00:00+00:00",
        },
      ],
      total: 1,
    })),
    adminSystemStatus: vi.fn(async () => ({
      services: [
        {
          name: "ingestion",
          status: "healthy",
          last_check: "2026-06-28T00:00:00+00:00",
          latency_ms: 0,
        },
      ],
      overall: "healthy",
    })),
    adminLLMProviders: vi.fn(async () => ({
      providers: [
        {
          name: "deepseek",
          category: "fast_extract",
          status: "healthy",
          last_success: "2026-06-28T00:00:00+00:00",
          error_rate_pct: 0,
        },
      ],
    })),
    adminGetMaintenance: vi.fn(async () => ({
      enabled: false,
      message: "",
      estimated_duration_minutes: 0,
      updated_at: "2026-06-28T00:00:00+00:00",
    })),
    adminListSso: vi.fn(async () => ({ configurations: [] })),
    adminMetrics: vi.fn(async () => ({
      conversion: { screened: 4, converted: 2, conversion_rate: 0.5 },
      corpus: {
        total_observations: 23,
        buckets: 3,
        by_source: { public: 18, engagement: 5 },
      },
      economics: {
        products: {
          screening: {
            runs: 10,
            mean_cost_eur_cents: 4500,
            total_cost_eur_cents: 45000,
            price_eur_cents: 75000,
            gross_margin_pct: 0.94,
          },
        },
        cost_by_run_eur_cents: {},
        spend_by_org_eur_cents: {},
        reference_full_price_eur_cents: 900000,
      },
      usage: {
        deals: 3,
        runs: 7,
        screening_runs: 4,
        full_runs: 3,
        runs_this_quarter: 5,
        runs_prev_quarter: 2,
        qoq_delta: 3,
      },
    })),
    adminQuote: vi.fn(async (band: string, docs: number, depth: string) => ({
      revenue_band: band,
      doc_count: docs,
      depth,
      quote_cents: 1_140_000,
    })),
  };
});

function renderPanel() {
  return render(
    <ToastProvider>
      <AdminPanel />
      <Toasts />
    </ToastProvider>,
  );
}

describe("AdminPanel", () => {
  it("renders the default Users section with the seeded admin", async () => {
    renderPanel();
    await waitFor(() => {
      expect(screen.getByText("admin@fany.example")).toBeInTheDocument();
    });
    expect(screen.getByRole("heading", { name: /Users \(/ })).toBeInTheDocument();
  });

  it("renders every section when navigated to", async () => {
    const user = userEvent.setup();
    renderPanel();
    // Users is the default.
    await waitFor(() => expect(screen.getByText("admin@fany.example")).toBeInTheDocument());
    // Organizations
    await user.click(screen.getByRole("tab", { name: "Organizations" }));
    await waitFor(() => expect(screen.getByText("enterprise")).toBeInTheDocument());
    // Licenses
    await user.click(screen.getByRole("tab", { name: "Licenses" }));
    await waitFor(() => expect(screen.getByText("€2,000/mo")).toBeInTheDocument());
    // Feature flags
    await user.click(screen.getByRole("tab", { name: "Feature flags" }));
    await waitFor(() => expect(screen.getByText("portfolio_monitoring")).toBeInTheDocument());
    // Audit logs
    await user.click(screen.getByRole("tab", { name: "Audit logs" }));
    await waitFor(() => expect(screen.getByText("user.invited")).toBeInTheDocument());
    // System
    await user.click(screen.getByRole("tab", { name: "System" }));
    await waitFor(() => expect(screen.getByText("ingestion")).toBeInTheDocument());
  });
});

// AdminSsoSection regression: the SSO nav tab is present and renders the
// empty state (AGENTS_16 §2.9 admin SSO UI).
it("renders the SSO section when navigated to", async () => {
  const user = userEvent.setup();
  renderPanel();
  await user.click(screen.getByRole("tab", { name: "SSO" }));
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: "SSO configurations" })).toBeInTheDocument(),
  );
  expect(screen.getByText("No SSO configurations yet.")).toBeInTheDocument();
  expect(adminListSso).toHaveBeenCalled();
});

// MetricsSection: the screened→full conversion and corpus-growth stats
// (AGENTS_24/25 admin dashboard — the plan's sales + moat metrics).
it("renders the Metrics section with conversion and corpus stats", async () => {
  const user = userEvent.setup();
  renderPanel();
  await user.click(screen.getByRole("tab", { name: "Metrics" }));
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: "Growth metrics" })).toBeInTheDocument(),
  );
  expect(screen.getByText("50%")).toBeInTheDocument();
  expect(screen.getByText(/2 of 4 screened/)).toBeInTheDocument();
  expect(screen.getByText("23")).toBeInTheDocument();
  expect(screen.getByText(/3 sector buckets/)).toBeInTheDocument();
  expect(screen.getByText("public: 18")).toBeInTheDocument();
  // AGENTS_28 unit economics: gross margin per product (the CFO stat).
  expect(screen.getByText("94%")).toBeInTheDocument();
  expect(screen.getByText(/Unit economics/)).toBeInTheDocument();
  // AGENTS_29.1 usage rollup: runs by mode + QoQ (the renewal view).
  expect(screen.getByText(/Usage \(renewal view\)/)).toBeInTheDocument();
  expect(screen.getByText("deals touched")).toBeInTheDocument();
  expect(screen.getByText(/4 screening \/ 3 full/)).toBeInTheDocument();
  expect(screen.getByText("+3")).toBeInTheDocument();
});

// QuoteTool (AGENTS_28.4): band × docs × depth → the deterministic quote.
it("quotes an engagement from the sales tool", async () => {
  const user = userEvent.setup();
  renderPanel();
  await user.click(screen.getByRole("tab", { name: "Metrics" }));
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: "Growth metrics" })).toBeInTheDocument(),
  );
  await user.click(screen.getByRole("button", { name: "Quote" }));
  await waitFor(() =>
    expect(screen.getByTestId("quote-result")).toHaveTextContent("€11,400"),
  );
});
