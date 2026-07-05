// AGENTS_22 OpenFlagsWidget: open flags across my deals, worst deal first.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { OpenFlagsWidget } from "./OpenFlagsWidget";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getOpenFlags: vi.fn() };
});

import { getOpenFlags } from "../lib/bff";

describe("OpenFlagsWidget", () => {
  it("lists deals with open-flag counts and total", async () => {
    (getOpenFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
      total_open: 7,
      deals: [
        { deal_id: "DEAL_A", open_count: 5, flags: [] },
        { deal_id: "DEAL_B", open_count: 2, flags: [] },
      ],
    });
    render(<OpenFlagsWidget />);
    await waitFor(() => expect(screen.getByText("DEAL_A")).toBeInTheDocument());
    expect(screen.getByText("7")).toBeInTheDocument(); // total badge
    expect(screen.getByText("5 open")).toBeInTheDocument();
  });

  it("clicking a deal calls onSelectDeal", async () => {
    (getOpenFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
      total_open: 5,
      deals: [{ deal_id: "DEAL_A", open_count: 5, flags: [] }],
    });
    const onSelect = vi.fn();
    render(<OpenFlagsWidget onSelectDeal={onSelect} />);
    await waitFor(() => expect(screen.getByText("DEAL_A")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "DEAL_A" }));
    expect(onSelect).toHaveBeenCalledWith("DEAL_A");
  });

  it("shows an empty state when there are no open flags", async () => {
    (getOpenFlags as ReturnType<typeof vi.fn>).mockResolvedValue({ total_open: 0, deals: [] });
    render(<OpenFlagsWidget />);
    await waitFor(() => expect(screen.getByText(/no open flags/i)).toBeInTheDocument());
  });
});
