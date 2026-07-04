// AGENTS_20 EvidencePanel: rule card + highlighted source page.
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EvidencePanel } from "./EvidencePanel";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, getEvidence: vi.fn(), fetchEvidencePagePng: vi.fn() };
});

import { fetchEvidencePagePng, getEvidence } from "../lib/bff";

// jsdom lacks URL.createObjectURL / revokeObjectURL.
if (!URL.createObjectURL) URL.createObjectURL = vi.fn(() => "blob:mock");
if (!URL.revokeObjectURL) URL.revokeObjectURL = vi.fn();

describe("EvidencePanel", () => {
  it("shows the rule card and the highlighted source page", async () => {
    (getEvidence as ReturnType<typeof vi.fn>).mockResolvedValue({
      adjustment_id: "adj1",
      deal_id: "d1",
      rule_id: "cfi.lease.capitalisation",
      rule_version: "1.0.0",
      confidence: 0.9,
      source_refs: [
        // A leading page-less document ref must NOT hide the real page below.
        { document_id: "D12", page: null, bbox: null, quote: null },
        { document_id: "D12", page: 47, bbox: [1, 2, 3, 4], quote: "lease commitments" },
      ],
    });
    (fetchEvidencePagePng as ReturnType<typeof vi.fn>).mockResolvedValue("blob:evidence-page");
    render(<EvidencePanel adjustmentId="adj1" dealId="d1" />);

    await waitFor(() =>
      expect(screen.getByText("cfi.lease.capitalisation")).toBeInTheDocument(),
    );
    expect(screen.getByText("90%")).toBeInTheDocument();
    // The source page is fetched WITH auth (not a raw <img src> that would 401)
    // and rendered from the returned object URL.
    expect(fetchEvidencePagePng).toHaveBeenCalledWith("D12", 47, "d1", "adj1");
    const img = (await screen.findByRole("img", { name: /page 47/i })) as HTMLImageElement;
    expect(img.src).toContain("blob:evidence-page");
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
