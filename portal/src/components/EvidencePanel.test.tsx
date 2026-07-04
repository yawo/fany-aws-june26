// AGENTS_20 EvidencePanel: rule card + highlighted source page.
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EvidencePanel } from "./EvidencePanel";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getEvidence: vi.fn() };
});

import { getEvidence } from "../lib/bff";

describe("EvidencePanel", () => {
  it("shows the rule card and the highlighted source page", async () => {
    (getEvidence as ReturnType<typeof vi.fn>).mockResolvedValue({
      adjustment_id: "adj1",
      deal_id: "d1",
      rule_id: "cfi.lease.capitalisation",
      rule_version: "1.0.0",
      confidence: 0.9,
      source_refs: [
        { document_id: "D12", page: 47, bbox: [1, 2, 3, 4], quote: "lease commitments" },
      ],
    });
    render(<EvidencePanel adjustmentId="adj1" dealId="d1" />);

    await waitFor(() =>
      expect(screen.getByText("cfi.lease.capitalisation")).toBeInTheDocument(),
    );
    expect(screen.getByText("90%")).toBeInTheDocument();
    // The rendered source page image points at the BFF render endpoint.
    const img = screen.getByRole("img", { name: /page 47/i }) as HTMLImageElement;
    expect(img.src).toContain("/bff/evidence/document/D12/page/47");
    expect(img.src).toContain("adjustment_id=adj1");
    expect(screen.getByText(/\[D12 p\.47\]/)).toBeInTheDocument();
  });

  it("is honest when there is no citation", async () => {
    (getEvidence as ReturnType<typeof vi.fn>).mockResolvedValue({
      adjustment_id: "adj2",
      deal_id: "d1",
      rule_id: null,
      rule_version: null,
      confidence: null,
      source_refs: [],
    });
    render(<EvidencePanel adjustmentId="adj2" dealId="d1" />);
    await waitFor(() =>
      expect(screen.getByText(/no source citation/i)).toBeInTheDocument(),
    );
  });
});
