// AGENTS_26 ShareManager: create + revoke share links, show the access log.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ShareManager } from "./ShareManager";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, listShares: vi.fn(), createShare: vi.fn(), revokeShare: vi.fn() };
});

import { createShare, listShares, revokeShare } from "../lib/bff";

const ROW = {
  id: "S1",
  deal_id: "d1",
  artifact: "one_page",
  recipient_email: "lender@bank.com",
  watermark: true,
  created_at: "2026-07-05T00:00:00Z",
  expires_at: "2026-07-12T00:00:00Z",
  revoked: false,
  access_count: 14,
  last_access: "2026-07-05T09:30:00Z",
};

function renderManager() {
  return render(
    <ToastProvider>
      <Toasts />
      <ShareManager dealId="d1" />
    </ToastProvider>,
  );
}

describe("ShareManager", () => {
  it("shows the access log (opened 14×)", async () => {
    (listShares as ReturnType<typeof vi.fn>).mockResolvedValue({ deal_id: "d1", shares: [ROW] });
    renderManager();
    await waitFor(() => expect(screen.getByText("lender@bank.com")).toBeInTheDocument());
    expect(screen.getByText("14×")).toBeInTheDocument();
  });

  it("creates a share link", async () => {
    (listShares as ReturnType<typeof vi.fn>).mockResolvedValue({ deal_id: "d1", shares: [] });
    (createShare as ReturnType<typeof vi.fn>).mockResolvedValue({ id: "S2", token: "t", url: "/shares/t", expires_at: "x" });
    renderManager();
    await waitFor(() => expect(screen.getByText(/no share links/i)).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText(/recipient email/i), {
      target: { value: "lp@fund.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create share link/i }));
    await waitFor(() =>
      expect(createShare).toHaveBeenCalledWith("d1", {
        artifact: "one_page",
        recipient_email: "lp@fund.com",
      }),
    );
  });

  it("revokes a share link", async () => {
    (listShares as ReturnType<typeof vi.fn>).mockResolvedValue({ deal_id: "d1", shares: [ROW] });
    (revokeShare as ReturnType<typeof vi.fn>).mockResolvedValue(undefined);
    renderManager();
    await waitFor(() => expect(screen.getByText("lender@bank.com")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /revoke/i }));
    await waitFor(() => expect(revokeShare).toHaveBeenCalledWith("d1", "S1"));
  });
});
