// AGENTS_22 FlagBoard: status columns + move a flag through its lifecycle.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FlagBoard } from "./FlagBoard";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getFlagBoard: vi.fn(), setFlagStatus: vi.fn() };
});

import { getFlagBoard, setFlagStatus } from "../lib/bff";

function renderBoard() {
  return render(
    <ToastProvider>
      <Toasts />
      <FlagBoard dealId="d1" />
    </ToastProvider>,
  );
}

describe("FlagBoard", () => {
  it("assigns an open flag and reloads", async () => {
    (getFlagBoard as ReturnType<typeof vi.fn>)
      .mockResolvedValueOnce({
        deal_id: "d1",
        flags: [
          {
            flag_id: "F1",
            deal_id: "d1",
            status: "open",
            assignee: null,
            resolution_note: null,
            resolved_at: null,
            updated_at: "t",
          },
        ],
      })
      .mockResolvedValueOnce({
        deal_id: "d1",
        flags: [
          {
            flag_id: "F1",
            deal_id: "d1",
            status: "assigned",
            assignee: "me",
            resolution_note: null,
            resolved_at: null,
            updated_at: "t",
          },
        ],
      });
    (setFlagStatus as ReturnType<typeof vi.fn>).mockResolvedValue({});

    renderBoard();
    await waitFor(() => expect(screen.getByText("F1")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /assign/i }));
    await waitFor(() =>
      expect(setFlagStatus).toHaveBeenCalledWith("d1", "F1", { status: "assigned" }),
    );
  });

  it("rejecting a flag sends the resolution note (feeds the training loop)", async () => {
    (getFlagBoard as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      flags: [
        {
          flag_id: "F1",
          deal_id: "d1",
          status: "open",
          assignee: null,
          resolution_note: null,
          resolved_at: null,
          updated_at: "t",
        },
      ],
    });
    (setFlagStatus as ReturnType<typeof vi.fn>).mockResolvedValue({});

    renderBoard();
    await waitFor(() => expect(screen.getByText("F1")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText(/resolution note for F1/i), {
      target: { value: "already provisioned in FY23" },
    });
    fireEvent.click(screen.getByRole("button", { name: /reject: disagree/i }));
    await waitFor(() =>
      expect(setFlagStatus).toHaveBeenCalledWith("d1", "F1", {
        status: "resolved_rejected",
        resolution_note: "already provisioned in FY23",
        rejection_reason: "judgment_disagreement",
      }),
    );
  });

  it("a misread-input rejection is marked so it never retunes the rules", async () => {
    (getFlagBoard as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      flags: [
        {
          flag_id: "F2",
          deal_id: "d1",
          status: "open",
          assignee: null,
          resolution_note: null,
          resolved_at: null,
          updated_at: "t",
        },
      ],
    });
    (setFlagStatus as ReturnType<typeof vi.fn>).mockResolvedValue({});

    renderBoard();
    await waitFor(() => expect(screen.getByText("F2")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /reject: misread/i }));
    await waitFor(() =>
      expect(setFlagStatus).toHaveBeenCalledWith("d1", "F2", {
        status: "resolved_rejected",
        rejection_reason: "extraction_error",
      }),
    );
  });
});
