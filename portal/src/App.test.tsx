// Deal-context navigation (DESIGN_REVIEW_1 P0): deal-scoped tabs are disabled
// until a deal is selected, and picking a pipeline card (no ULID typing)
// activates them.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";

vi.mock("./lib/bff", async () => {
  const actual = await vi.importActual<typeof import("./lib/bff")>("./lib/bff");
  return {
    ...actual,
    getAccessToken: vi.fn(() => "test-token"),
    whoami: vi.fn(async () => ({
      user_id: "analyst-1",
      client_id: "client-7",
      deal_ids: [],
      org_id: "org-1",
      role: "analyst",
    })),
    dashboardSummary: vi.fn(async () => ({
      principal_id: "analyst-1",
      deals_total: 1,
      active: 1,
      completed: 0,
      credits_used: 1,
      credits_remaining: 9,
      license_tier: "professional",
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    dashboardPipeline: vi.fn(async () => ({
      principal_id: "analyst-1",
      columns: [
        {
          status: "in_progress",
          deals: [
            {
              deal_id: "01J0DEAL000000000000000001",
              client_id: "client-7",
              company: "Acme GmbH",
              last_activity: null,
              ebitda_delta_pct: 0.1,
              latest_run_id: null,
              latest_signal: null,
            },
          ],
        },
      ],
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    dashboardRecent: vi.fn(async () => ({
      principal_id: "analyst-1",
      analyses: [],
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    dashboardUsage: vi.fn(async () => ({
      principal_id: "analyst-1",
      license_tier: "professional",
      deals_this_quarter: 1,
      deals_included: 10,
      overage_deals: 0,
      credits_used: 1,
      credits_remaining: 9,
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    listTeams: vi.fn(async () => ({ teams: [] })),
  };
});

describe("App shell", () => {
  it("disables deal-scoped tabs until a deal is active, then activates them on pipeline-card click", async () => {
    render(<App />);

    const workspaceTab = await screen.findByRole("tab", { name: "Workspace" });
    expect(workspaceTab).toBeDisabled();
    expect(workspaceTab).toHaveAttribute("title", "Select a deal first");
    // the disabled reason must be visible without a hover, not just in the title attr
    expect(screen.getByText("select a deal first", { exact: false })).toBeInTheDocument();

    const card = (await screen.findByText("Acme GmbH")).closest("button");
    expect(card).toBeTruthy();
    fireEvent.click(card!);

    await waitFor(() => expect(screen.getByRole("tab", { name: "Workspace" })).not.toBeDisabled());
    expect(screen.getByText("Active deal")).toBeInTheDocument();
    // company name now appears both in the header switcher and context bar
    expect(screen.getAllByText("Acme GmbH").length).toBeGreaterThan(0);
  });

  it("renders a skip link targeting #main", async () => {
    render(<App />);
    await screen.findByRole("tab", { name: "Workspace" });
    const skipLink = screen.getByText("Skip to main content");
    expect(skipLink).toHaveAttribute("href", "#main");
  });
});
