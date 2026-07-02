import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DealSwitcher } from "./DealSwitcher";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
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
  };
});

describe("DealSwitcher", () => {
  it("shows a placeholder when no deal is active, and the active deal once set", () => {
    const { rerender } = render(<DealSwitcher activeDeal={null} onSelect={vi.fn()} open={false} onOpenChange={vi.fn()} />);
    expect(screen.getByText("Select a deal…")).toBeInTheDocument();

    rerender(
      <DealSwitcher
        activeDeal={{ deal_id: "01J0DEAL000000000000000001", company: "Acme GmbH", status: "in_progress" }}
        onSelect={vi.fn()}
        open={false}
        onOpenChange={vi.fn()}
      />,
    );
    expect(screen.getByText("Acme GmbH")).toBeInTheDocument();
  });

  it("loads deals and selects one by search when open", async () => {
    const onSelect = vi.fn();
    const onOpenChange = vi.fn();
    render(<DealSwitcher activeDeal={null} onSelect={onSelect} open={true} onOpenChange={onOpenChange} />);

    const item = await screen.findByRole("button", { name: /Acme GmbH/ });
    fireEvent.click(item);
    expect(onSelect).toHaveBeenCalledWith({
      deal_id: "01J0DEAL000000000000000001",
      company: "Acme GmbH",
      status: "in_progress",
      ebitda_delta_pct: 0.1,
    });
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("falls back to a raw ULID entry", async () => {
    const onSelect = vi.fn();
    render(<DealSwitcher activeDeal={null} onSelect={onSelect} open={true} onOpenChange={vi.fn()} />);

    await waitFor(() => expect(screen.queryByText("Loading deals…")).not.toBeInTheDocument());
    const ulidInput = screen.getByPlaceholderText("01J0DEAL000000000000000001");
    fireEvent.change(ulidInput, { target: { value: "01J0DEALFALLBACK00000000001" } });

    const openBtn = screen.getByText("Open");
    fireEvent.click(openBtn);
    expect(onSelect).toHaveBeenCalledWith({
      deal_id: "01J0DEALFALLBACK00000000001",
      company: "01J0DEALFALLBACK00000000001",
      status: "unknown",
    });
  });
});
