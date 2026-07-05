// AGENTS_20 BridgePanel: adjustment steps click through to the evidence panel.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BridgePanel } from "./BridgePanel";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getEbitdaBridge: vi.fn() };
});

import { getEbitdaBridge } from "../lib/bff";

const BRIDGE = {
  deal_id: "d1",
  steps: [
    { label: "Reported EBITDA", value: 0, cumulative: 1000, adjustment_id: null },
    { label: "Adj: related-party rent", value: 3200, cumulative: 4200, adjustment_id: "A1" },
    { label: "Adjusted EBITDA", value: 0, cumulative: 4200, adjustment_id: null },
  ],
};

describe("BridgePanel", () => {
  it("clicking an adjustment step opens its evidence", async () => {
    (getEbitdaBridge as ReturnType<typeof vi.fn>).mockResolvedValue(BRIDGE);
    const onSelect = vi.fn();
    render(<BridgePanel dealId="d1" onSelectAdjustment={onSelect} />);

    await waitFor(() => expect(screen.getByText(/related-party rent/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /related-party rent/ }));
    expect(onSelect).toHaveBeenCalledWith("A1");
  });

  it("anchor steps are not clickable", async () => {
    (getEbitdaBridge as ReturnType<typeof vi.fn>).mockResolvedValue(BRIDGE);
    const onSelect = vi.fn();
    render(<BridgePanel dealId="d1" onSelectAdjustment={onSelect} />);

    await waitFor(() => expect(screen.getByText("Reported EBITDA")).toBeInTheDocument());
    // Only the single adjustment step is a button.
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });
});
