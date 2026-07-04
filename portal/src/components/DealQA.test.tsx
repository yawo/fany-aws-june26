// AGENTS_21 DealQA: cited answers; citation click opens evidence.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DealQA } from "./DealQA";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, askDataRoom: vi.fn() };
});

import { askDataRoom } from "../lib/bff";

describe("DealQA", () => {
  it("shows a cited answer and calls onCite when a citation is clicked", async () => {
    (askDataRoom as ReturnType<typeof vi.fn>).mockResolvedValue({
      question: "exposure?",
      deal_id: "d1",
      answer: "The third-party acquirer exposure is EUR 1.9bn.",
      citations: [{ document_id: "D12", page: 47, quote: "exposure" }],
      confidence: 0.82,
      found: true,
    });
    const onCite = vi.fn();
    render(<DealQA dealId="d1" onCite={onCite} />);

    fireEvent.change(screen.getByLabelText("Question"), {
      target: { value: "exposure?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /ask/i }));

    await waitFor(() =>
      expect(screen.getByText(/third-party acquirer exposure/i)).toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: /\[D12 p\.47\]/ }));
    expect(onCite).toHaveBeenCalledWith("D12", 47);
  });

  it("renders a not-found answer with no citations", async () => {
    (askDataRoom as ReturnType<typeof vi.fn>).mockResolvedValue({
      question: "obscure?",
      deal_id: "d1",
      answer: "Not found in the data room.",
      citations: [],
      confidence: 0,
      found: false,
    });
    render(<DealQA dealId="d1" />);
    fireEvent.change(screen.getByLabelText("Question"), {
      target: { value: "obscure?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /ask/i }));
    await waitFor(() =>
      expect(screen.getByText(/not found in the data room/i)).toBeInTheDocument(),
    );
  });
});
