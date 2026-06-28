// Feedback form (Red flags): submit -> appears in audit trail.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RedFlags } from "./RedFlags";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    flags: vi.fn(),
    submitFeedback: vi.fn(),
  };
});

import { flags as fetchFlags, submitFeedback } from "../lib/bff";

function renderFlags() {
  return render(
    <ToastProvider>
      <Toasts />
      <RedFlags dealId="d1" analystId="analyst-1" />
    </ToastProvider>,
  );
}

describe("RedFlags", () => {
  it("renders ranked flags with verification steps", async () => {
    (fetchFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      flags: [
        {
          ulid: "01J0FG1",
          category: "Related-party revenue",
          materiality: "high",
          confidence: 0.78,
          rule_id: "cfi.revenue.related_party",
          extra: { recommended_verification: "Confirm with customer list." },
        },
      ],
    });
    renderFlags();
    await waitFor(() => {
      expect(screen.getByText("Related-party revenue")).toBeInTheDocument();
    });
    expect(screen.getByText(/Confirm with customer list/i)).toBeInTheDocument();
    expect(screen.getByText("high")).toBeInTheDocument();
  });

  it("submits confirmed feedback and reloads", async () => {
    (fetchFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      flags: [
        { ulid: "01J0FG1", category: "X", materiality: "high", confidence: 0.5, rule_id: "r" },
      ],
    });
    (submitFeedback as ReturnType<typeof vi.fn>).mockResolvedValue({ ulid: "FB" });
    renderFlags();
    await waitFor(() => expect(screen.getByText("X")).toBeInTheDocument());
    const confirm = screen.getByRole("button", { name: /Confirm/i });
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(submitFeedback).toHaveBeenCalledWith(expect.objectContaining({
        decision: "confirmed",
        analyst_id: "analyst-1",
        deal_id: "d1",
      })),
    );
    await waitFor(() => expect(screen.getByText(/Flag confirmed/i)).toBeInTheDocument());
  });

  it("modify flow submits modified_payload to AGENTS_08", async () => {
    (fetchFlags as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      flags: [
        {
          ulid: "01J0FG1",
          category: "Related-party revenue",
          materiality: "high",
          confidence: 0.6,
          rule_id: "cfi.revenue.related_party",
          extra: { recommended_verification: "Check customer list." },
        },
      ],
    });
    (submitFeedback as ReturnType<typeof vi.fn>).mockResolvedValue({ ulid: "FB" });
    renderFlags();
    await waitFor(() => expect(screen.getByText("Related-party revenue")).toBeInTheDocument());

    // 1. Clicking Modify opens the inline JSON editor (aria-expanded).
    const modify = screen.getByRole("button", { name: /Modify/i });
    fireEvent.click(modify);
    await waitFor(() => expect(screen.getByRole("group", { name: /Modify flag payload/i })).toBeInTheDocument());

    // 2. Edit the draft payload.
    const textarea = screen.getByLabelText(/Modified payload/i);
    fireEvent.change(textarea, {
      target: { value: JSON.stringify({ materiality: "medium", note: "re-scored" }) },
    });

    // 3. Submitting sends decision=modified + modified_payload to the BFF.
    fireEvent.click(screen.getByRole("button", { name: /Submit modification/i }));
    await waitFor(() =>
      expect(submitFeedback).toHaveBeenCalledWith(expect.objectContaining({
        decision: "modified",
        analyst_id: "analyst-1",
        deal_id: "d1",
        modified_payload: { materiality: "medium", note: "re-scored" },
      })),
    );
    await waitFor(() => expect(screen.getByText(/Flag modified/i)).toBeInTheDocument());
  });
});
