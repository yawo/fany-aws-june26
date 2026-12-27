// UX sprint 1+2: workstream panel states + finding review actions.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { DiligencePanel } from "./DiligencePanel";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";
import { BffError, getDiligence, listRuns, reviewFinding } from "../lib/bff";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    getDiligence: vi.fn(),
    listRuns: vi.fn(),
    reviewFinding: vi.fn(),
  };
});

const RESULT = {
  deal_id: "d1",
  run_id: "r1",
  diligence_result: {
    selected_workstreams: ["data_room", "financial_dd", "commercial_dd", "lbo_review", "spa_review"],
    stages: [
      { stage_id: "s1", workstream: "data_room", status: "complete" },
      { stage_id: "s2", workstream: "financial_dd", status: "complete" },
      { stage_id: "s3", workstream: "commercial_dd", status: "skipped", reason: "feature_flag_disabled" },
      { stage_id: "s4", workstream: "lbo_review", status: "blocked", reason: "reliability low" },
      { stage_id: "s5", workstream: "spa_review", status: "skipped", reason: "feature_flag_disabled" },
    ],
    findings: [
      {
        id: "f1",
        workstream: "financial_dd",
        category: "ebitda_adjustment",
        title: "Owner salary add-back",
        amount: 250000,
        currency: "EUR",
        support_grade: "B",
        confidence: 0.9,
        status: "proposed",
        is_material: true,
        source_refs: [
          { id: "sr1", kind: "document", document_id: "doc9", page: 12 },
        ],
      },
      {
        id: "f2",
        workstream: "financial_dd",
        category: "net_debt",
        title: "Uncited debt-like item",
        amount: 999999,
        currency: "EUR",
        support_grade: "D",
        confidence: 0.4,
        status: "disputed",
        source_refs: [],
      },
    ],
    open_items: [
      { id: "o1", title: "TB missing", status: "open", blocking_workstreams: ["financial_dd"] },
    ],
    conclusion_status: "partial",
    ingestion_assessment: { readiness: "ready" },
    reconciliation_assessment: { reliability: "low" },
    commercial_case: null,
    model_assessment: { status: "blocked", reliability_gate: "low" },
    spa_assessment: null,
  },
};

function renderPanel() {
  return render(
    <ToastProvider>
      <Toasts />
      <DiligencePanel dealId="d1" runId="r1" />
    </ToastProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("DiligencePanel", () => {
  it("shows five workstreams, not-enabled honestly, grades and citations", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getAllByText("Financial DD").length).toBeGreaterThan(0));
    expect(screen.getAllByText("Data room").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Commercial DD").length).toBeGreaterThan(0);
    expect(screen.getAllByText("LBO review").length).toBeGreaterThan(0);
    expect(screen.getAllByText("SPA review").length).toBeGreaterThan(0);
    expect(screen.getAllByText("not enabled")).toHaveLength(2);
    expect(screen.getByText("Grade B")).toBeInTheDocument();
    expect(screen.getByText(/document doc9 p\.12/)).toBeInTheDocument();
    expect(screen.getByText(/250,000 EUR/)).toBeInTheDocument();
    // Uncited amount withheld, disputed hint shown.
    expect(screen.queryByText(/999,999/)).not.toBeInTheDocument();
    expect(screen.getByText(/not assessed \(no source citation\)/)).toBeInTheDocument();
    expect(screen.getByText(/conclusion capped at partial/)).toBeInTheDocument();
  });

  it("accept sends status+note only and refetches", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    (reviewFinding as ReturnType<typeof vi.fn>).mockResolvedValue({
      deal_id: "d1",
      run_id: "r1",
      finding: { ...RESULT.diligence_result.findings[0], status: "accepted" },
      changed: true,
    });
    renderPanel();
    await waitFor(() => expect(screen.getByText("Owner salary add-back")).toBeInTheDocument());
    fireEvent.change(
      screen.getByLabelText("Reviewer note for Owner salary add-back"),
      { target: { value: "Tied to payroll p.12" } },
    );
    fireEvent.click(screen.getAllByRole("button", { name: "Accept" })[0]);
    await waitFor(() =>
      expect(reviewFinding).toHaveBeenCalledWith("d1", "r1", "f1", {
        status: "accepted",
        reviewer_note: "Tied to payroll p.12",
      }),
    );
    await waitFor(() => expect(getDiligence).toHaveBeenCalledTimes(2));
  });

  it("surfaces server review error (accepted without rationale/refs)", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    (reviewFinding as ReturnType<typeof vi.fn>).mockRejectedValue(
      new BffError("accepted finding requires source refs", 422),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByText("Uncited debt-like item")).toBeInTheDocument());
    fireEvent.click(screen.getAllByRole("button", { name: "Accept" })[1]);
    await waitFor(() =>
      expect(screen.getByText("accepted finding requires source refs")).toBeInTheDocument(),
    );
  });

  it("empty state when no run / legacy 404", async () => {
    (listRuns as ReturnType<typeof vi.fn>).mockResolvedValue({ runs: [], count: 0 });
    render(
      <ToastProvider>
        <DiligencePanel dealId="d1" />
      </ToastProvider>,
    );
    await waitFor(() =>
      expect(screen.getByText(/No diligence result yet/)).toBeInTheDocument(),
    );
  });

  it("filters findings by status", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getByText("Owner salary add-back")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/Review status/), {
      target: { value: "disputed" },
    });
    expect(screen.queryByText("Owner salary add-back")).not.toBeInTheDocument();
    expect(screen.getByText("Uncited debt-like item")).toBeInTheDocument();
  });
});
