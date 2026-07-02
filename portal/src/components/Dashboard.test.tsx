// Dashboard component (AGENTS_12): renders pipeline + recent + usage from the
// mocked BFF; quick actions are wired.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Dashboard } from "./Dashboard";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    dashboardSummary: vi.fn(async () => ({
      principal_id: "analyst-1",
      deals_total: 3,
      active: 2,
      completed: 1,
      credits_used: 3,
      credits_remaining: 7,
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
              last_activity: "2026-01-01T00:00:00Z",
              ebitda_delta_pct: 0.1,
              latest_run_id: "01J0RUN0000000000000000001",
              latest_signal: "Proceed",
            },
          ],
        },
        { status: "pending", deals: [] },
        { status: "completed", deals: [] },
      ],
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    dashboardRecent: vi.fn(async () => ({
      principal_id: "analyst-1",
      analyses: [
        {
          deal_id: "01J0DEAL000000000000000001",
          client_id: "client-7",
          company: "Acme GmbH",
          run_id: "01J0RUN0000000000000000001",
          finished_at: "2026-01-01T00:00:00Z",
          signal: "Proceed",
          confidence: 0.82,
          one_page_pdf_url: "/output/01J0DEAL000000000000000001/one_page.pdf",
        },
      ],
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
    dashboardUsage: vi.fn(async () => ({
      principal_id: "analyst-1",
      license_tier: "professional",
      deals_this_quarter: 2,
      deals_included: 10,
      overage_deals: 0,
      credits_used: 2,
      credits_remaining: 8,
      generated_at: "2026-01-01T00:00:00Z",
      degraded: [],
    })),
  };
});

import {
  dashboardPipeline,
  dashboardRecent,
  dashboardSummary,
  dashboardUsage,
  type ActiveDeal,
} from "../lib/bff";

function setup(onNewDeal?: () => void, onUpload?: () => void, onSelectDeal?: (deal: ActiveDeal) => void) {
  return render(
    <ToastProvider>
      <Toasts />
      <Dashboard onNewDeal={onNewDeal} onUpload={onUpload} onSelectDeal={onSelectDeal} />
    </ToastProvider>,
  );
}

describe("Dashboard", () => {
  it("renders hero stats from the BFF summary", async () => {
    setup();
    await waitFor(() => {
      expect(dashboardSummary).toHaveBeenCalled();
      expect(dashboardPipeline).toHaveBeenCalled();
      expect(dashboardRecent).toHaveBeenCalled();
      expect(dashboardUsage).toHaveBeenCalled();
    });
    expect(screen.getByText("3")).toBeInTheDocument();
    expect(screen.getByText("professional")).toBeInTheDocument();
  });

  it("renders the deal pipeline column with the EBITDA delta", async () => {
    setup();
    // "Acme GmbH" appears in both the pipeline card and the recent-analyses
    // list, so scope to the in-progress pipeline column.
    const col = await screen.findByLabelText("Pipeline in_progress");
    expect(col).toHaveTextContent("Acme GmbH");
    expect(col).toHaveTextContent(/EBITDA Δ \+10\.0%/);
  });

  it("renders the recent analysis with a one-page link", async () => {
    setup();
    const link = await screen.findByText("One-page");
    expect(link).toHaveAttribute(
      "href",
      "/output/01J0DEAL000000000000000001/one_page.pdf",
    );
  });

  it("fires onNewDeal when the New deal button is clicked", async () => {
    const onNewDeal = vi.fn();
    setup(onNewDeal);
    const btn = await screen.findByText("New deal");
    btn.click();
    expect(onNewDeal).toHaveBeenCalled();
  });

  it("opens a deal (no ULID typing) by clicking a pipeline card", async () => {
    const onSelectDeal = vi.fn();
    setup(undefined, undefined, onSelectDeal);
    const col = await screen.findByLabelText("Pipeline in_progress");
    const card = within(col).getByText("Acme GmbH").closest("button");
    expect(card).toBeTruthy();
    fireEvent.click(card!);
    expect(onSelectDeal).toHaveBeenCalledWith({
      deal_id: "01J0DEAL000000000000000001",
      company: "Acme GmbH",
      status: "in_progress",
      ebitda_delta_pct: 0.1,
    });
  });

  it("opens a deal by clicking a recent-analysis row", async () => {
    const onSelectDeal = vi.fn();
    setup(undefined, undefined, onSelectDeal);
    const row = (await screen.findByText("One-page")).closest('[role="button"]');
    expect(row).toBeTruthy();
    fireEvent.click(row!);
    expect(onSelectDeal).toHaveBeenCalledWith({
      deal_id: "01J0DEAL000000000000000001",
      company: "Acme GmbH",
      status: "completed",
    });
  });
});
