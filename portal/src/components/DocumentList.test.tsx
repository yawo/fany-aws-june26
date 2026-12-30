import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DocumentList } from "./DocumentList";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    listDocuments: vi.fn().mockResolvedValue({
      documents: [
        {
          ulid: "doc1",
          filename: "comptes_2024.pdf",
          kind: "annual_report",
          status: "extracted",
          classification_confidence: 0.9,
          classification_via: "rule",
        },
      ],
    }),
    getDocumentExtraction: vi.fn().mockResolvedValue({
      text_blocks: [{ text: "Chiffre d'affaires 45 600" }],
      tables: [{ rows: [] }],
    }),
  };
});

describe("DocumentList", () => {
  it("loads documents on mount and expands extraction detail", async () => {
    render(<DocumentList dealId="d1" refreshKey={0} />);
    const row = await screen.findByText("comptes_2024.pdf");
    fireEvent.click(row);
    expect(await screen.findByText(/Chiffre d'affaires/)).toBeTruthy();
    expect(screen.getByText(/90%/)).toBeTruthy();
    expect(screen.getByText(/shown as tables below/)).toBeTruthy();
  });
});
