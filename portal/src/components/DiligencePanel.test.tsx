// UX sprint 1+2: workstream panel states + finding review actions.
// UX sprint 3+4: readiness, open items, copy request list, sort, citations.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { DiligencePanel, buildRequestList } from "./DiligencePanel";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";
import {
  BffError,
  fetchEvidencePagePng,
  getDataRoomReadiness,
  getDiligence,
  listRuns,
  reviewFinding,
} from "../lib/bff";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    getDiligence: vi.fn(),
    getDataRoomReadiness: vi.fn(),
    fetchEvidencePagePng: vi.fn(),
    listRuns: vi.fn(),
    reviewFinding: vi.fn(),
  };
});

const READINESS = {
  readiness: "partial",
  template: "financial_dd",
  groups: [
    { group: "annual_report", status: "present", document_ulids: ["d1", "d2"] },
    { group: "audit_opinion", status: "Missing", document_ulids: [] },
    { group: "interim", status: "not_applicable", document_ulids: [] },
  ],
  missing_periods: [
    { group: "audit_opinion", period: "2024", reason: "missing_document" },
  ],
  counts: {
    documents: 7,
    unknown_classifications: 1,
    review_required: 2,
    failed: 0,
  },
};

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
      {
        id: "o2",
        title: "Covenant certificate",
        why_it_matters: "Needed for net debt",
        owner: "seller",
        status: "requested",
        blocking_workstreams: ["financial_dd"],
        related_finding_ids: ["f1"],
      },
      {
        id: "o1",
        title: "TB missing",
        why_it_matters: "Tie-out cannot run",
        status: "open",
        blocking_workstreams: ["data_room", "financial_dd"],
      },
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
  (getDataRoomReadiness as ReturnType<typeof vi.fn>).mockResolvedValue(READINESS);
});

describe("DiligencePanel", () => {
  it("shows five workstreams, not-enabled honestly, grades and citations", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getAllByText("Financial due diligence").length).toBeGreaterThan(0));
    expect(screen.getAllByText("Data room").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Commercial due diligence").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Buyout model review").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sale agreement review").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Not enabled")).toHaveLength(2);
    expect(screen.getByText("Evidence: cited")).toBeInTheDocument();
    expect(screen.getByText(/Source document, p.12/)).toBeInTheDocument();
    expect(screen.getByText(/250,000 EUR/)).toBeInTheDocument();
    // Uncited amount withheld, disputed hint shown.
    expect(screen.queryByText(/999,999/)).not.toBeInTheDocument();
    expect(screen.getByText(/not assessed \(no source citation\)/)).toBeInTheDocument();
    expect(screen.getByText(/overall conclusion stays/)).toBeInTheDocument();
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

  it("shows readiness groups, missing periods and counts", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getByText("Annual report")).toBeInTheDocument());
    expect(screen.getByText(/Received · 2 docs/)).toBeInTheDocument();
    expect(screen.getByText("Missing")).toBeInTheDocument();
    expect(screen.getByText(/Missing periods: Audit opinion 2024/)).toBeInTheDocument();
    expect(screen.getByText(/7 documents · 1 unclassified document/)).toBeInTheDocument();
  });

  it("open items blocking-first, filterable, with owner and linked finding", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getByText("TB missing")).toBeInTheDocument());
    const items = screen.getAllByText(/TB missing|Covenant certificate/);
    expect(items[0]).toHaveTextContent("TB missing");
    expect(screen.getByText(/Blocks Data room, Financial due diligence/)).toBeInTheDocument();
    expect(screen.getByText(/Owner: seller · linked finding: Owner salary add-back/)).toBeInTheDocument();
    expect(screen.getByText(/Owner: not assigned yet/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Blocking/), { target: { value: "data_room" } });
    expect(screen.getByText("TB missing")).toBeInTheDocument();
    expect(screen.queryByText("Covenant certificate")).not.toBeInTheDocument();
  });

  it("copy request list writes plain text and toasts", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    renderPanel();
    await waitFor(() => expect(screen.getByText("TB missing")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Copy request list" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1));
    const text = writeText.mock.calls[0][0] as string;
    expect(text).toContain("1. TB missing — Tie-out cannot run (blocks: Data room, Financial due diligence)");
    expect(text).toContain("2. Covenant certificate");
    await waitFor(() =>
      expect(screen.getByText(/Request list copied/)).toBeInTheDocument(),
    );
  });

  it("buildRequestList is deterministic plain text", () => {
    expect(buildRequestList([])).toBe("Data room — outstanding requests\n");
  });

  it("citation click opens source page; findings sorted material first", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue(RESULT);
    (fetchEvidencePagePng as ReturnType<typeof vi.fn>).mockResolvedValue("blob:x");
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    renderPanel();
    await waitFor(() => expect(screen.getByText("Owner salary add-back")).toBeInTheDocument());
    const titles = screen.getAllByText(/Owner salary add-back|Uncited debt-like item/);
    expect(titles[0]).toHaveTextContent("Owner salary add-back");
    fireEvent.click(screen.getByRole("button", { name: /Open source page/ }));
    await waitFor(() =>
      expect(fetchEvidencePagePng).toHaveBeenCalledWith("doc9", 12, "d1"),
    );
    await waitFor(() => expect(open).toHaveBeenCalledWith("blob:x", "_blank", "noreferrer"));
  });

  it("no open items empty state + readiness failure is non-fatal", async () => {
    (getDiligence as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...RESULT,
      diligence_result: { ...RESULT.diligence_result, open_items: [] },
    });
    (getDataRoomReadiness as ReturnType<typeof vi.fn>).mockRejectedValue(
      new BffError("boom", 500),
    );
    renderPanel();
    await waitFor(() =>
      expect(screen.getByText(/No open items/)).toBeInTheDocument(),
    );
    expect(screen.getByText(/Readiness unavailable/)).toBeInTheDocument();
    expect(screen.getByText("Owner salary add-back")).toBeInTheDocument();
  });
});
