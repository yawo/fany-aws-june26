// Workspace: clicking a flag opens the evidence drill-down (AGENTS_20/22 flow).
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Workspace } from "./Workspace";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    listDocuments: vi.fn().mockResolvedValue({ documents: [] }),
    getRun: vi.fn().mockRejectedValue(new Error("no run")),
    listRuns: vi.fn().mockResolvedValue({ runs: [], count: 0 }),
    getDiligence: vi.fn(),
    reviewFinding: vi.fn(),
    getFlagBoard: vi.fn().mockResolvedValue({
      deal_id: "d1",
      flags: [
        {
          flag_id: "01J0FLG1",
          deal_id: "d1",
          status: "open",
          assignee: null,
          resolution_note: null,
          resolved_at: null,
          updated_at: "t",
        },
      ],
    }),
    getEvidence: vi.fn().mockResolvedValue({
      adjustment_id: "01J0FLG1",
      deal_id: "d1",
      rule_id: "cfi.related_party.acquirer",
      rule_version: "1.0.0",
      confidence: 0.9,
      source_refs: [],
    }),
  };
});

describe("Workspace evidence flow", () => {
  it("opens the evidence panel when a flag is clicked", async () => {
    render(
      <ToastProvider>
        <Toasts />
        <Workspace dealId="d1" clientId="c1" />
      </ToastProvider>,
    );

    // The flag board loads a flag card...
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "01J0FLG1" })).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "01J0FLG1" }));

    // ...clicking it drills into the evidence (the rule that fired).
    await waitFor(() =>
      expect(screen.getByText("cfi.related_party.acquirer")).toBeInTheDocument(),
    );
  });
});
