// Graph explorer mock: renders nodes + edges + opens provenance trace.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GraphExplorer } from "./GraphExplorer";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    queryGraph: vi.fn(),
    traceProvenance: vi.fn(),
  };
});

import { queryGraph, traceProvenance } from "../lib/bff";

function renderGraph() {
  return render(
    <ToastProvider>
      <Toasts />
      <GraphExplorer dealId="d1" />
    </ToastProvider>,
  );
}

describe("GraphExplorer", () => {
  it("renders nodes + edges from the graph read API", async () => {
    (queryGraph as ReturnType<typeof vi.fn>).mockResolvedValue({
      nodes: [{ ulid: "01J0NOD", label: "Company", name: "ACME" }],
      edges: [{ from: "01J0NOD", to: "01J0RP", type: "REPORTS" }],
      count: 1,
      total: 1,
      depth: 3,
      limit: 200,
      offset: 0,
    });
    renderGraph();
    await waitFor(() => {
      expect(screen.getByText("ACME")).toBeInTheDocument();
    });
    expect(
      screen.getByRole("img", { name: /knowledge graph/i }),
    ).toBeInTheDocument();
  });

  it("opens provenance on node click", async () => {
    (queryGraph as ReturnType<typeof vi.fn>).mockResolvedValue({
      nodes: [{ ulid: "01J0NOD", label: "Company", name: "ACME" }],
      edges: [],
      count: 1,
      total: 1,
      depth: 3,
      limit: 200,
      offset: 0,
    });
    (traceProvenance as ReturnType<typeof vi.fn>).mockResolvedValue({
      entity_ulid: "01J0NOD",
      deal_id: "d1",
      chain: [
        {
          ulid: "01J0NOD",
          kind: "Company",
          via: "root",
          quote: "ACME GmbH annual report",
          page: 1,
        },
      ],
      source_documents: [],
      audit_events: [],
    });
    renderGraph();
    await waitFor(() => expect(screen.getByText("ACME")).toBeInTheDocument());
    const group = document.querySelector("g");
    expect(group).toBeTruthy();
    fireEvent.click(group as unknown as Element);
    await waitFor(() => {
      expect(screen.getByText(/ACME GmbH annual report/i)).toBeInTheDocument();
    });
  });
});
