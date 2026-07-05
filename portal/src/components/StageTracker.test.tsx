// AGENTS_23 StageTracker: shows pipeline progress + preliminary flags, and
// preliminary flags click through to the evidence panel.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { StageTracker } from "./StageTracker";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getRunProgress: vi.fn() };
});

import { getRunProgress } from "../lib/bff";

const PROGRESS = {
  run_id: "r1",
  stages: [{ stage: "agents", ts: "2026-01-01T00:00:00Z" }],
  current_stage: "agents",
  stages_total: 6,
  stages_done: 4,
  preliminary_flags: [{ flag_id: "F1", title: "Related-party rent", status: "PRELIMINARY" }],
  complete: false,
};

describe("StageTracker", () => {
  it("renders stage progress and a preliminary flag that clicks through", async () => {
    (getRunProgress as ReturnType<typeof vi.fn>).mockResolvedValue(PROGRESS);
    const onSelect = vi.fn();
    render(<StageTracker dealId="d1" runId="r1" onSelectFlag={onSelect} />);

    await waitFor(() => expect(screen.getByText(/4\/6 stages/)).toBeInTheDocument());
    expect(screen.getByText(/Preliminary flags/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Related-party rent/ }));
    expect(onSelect).toHaveBeenCalledWith("F1");
  });

  it("drops the PRELIMINARY badge once the run is complete", async () => {
    (getRunProgress as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...PROGRESS,
      current_stage: "completed",
      stages_done: 6,
      complete: true,
    });
    render(<StageTracker dealId="d1" runId="r1" />);

    await waitFor(() => expect(screen.getByText(/6\/6 stages/)).toBeInTheDocument());
    expect(screen.queryByText("PRELIMINARY")).not.toBeInTheDocument();
    expect(screen.getByText(/^Flags$/)).toBeInTheDocument();
  });
});
