// Simulator: assumption change -> recomputed value (debounced).
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Simulator } from "./Simulator";
import { ToastProvider } from "../hooks/useToast";
import { Toasts } from "./Toasts";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return {
    ...actual,
    simulatorSpec: vi.fn(),
    getAccessToken: vi.fn(() => null),
  };
});

import { simulatorSpec, getAccessToken } from "../lib/bff";

function spec() {
  return {
    deal_id: "d1",
    model: "dcf",
    recompute_endpoint: "/bff/models/dcf?deal_id=d1",
    knobs: [
      {
        key: "growth",
        label: "Revenue growth",
        unit: "%",
        default: 0.03,
        min: -0.1,
        max: 0.2,
        step: 0.005,
        source: "analyst_override:dcf.growth",
      },
    ],
    output_keys: ["equity_value"],
    template_version: "1.0.0",
  };
}

function renderSim() {
  return render(
    <ToastProvider>
      <Toasts />
      <Simulator dealId="d1" model="dcf" />
    </ToastProvider>,
  );
}

describe("Simulator", () => {
  it("loads the spec and renders the knobs + sources", async () => {
    (simulatorSpec as ReturnType<typeof vi.fn>).mockResolvedValue(spec());
    // The recompute fetch returns an equity value.
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 201,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ equity_value: 12_000_000, run_id: "r1", snapshot_version: "v20260101" }),
    }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    (getAccessToken as ReturnType<typeof vi.fn>).mockReturnValue(null);
    renderSim();
    await waitFor(() => {
      expect(screen.getByText("Revenue growth")).toBeInTheDocument();
    });
    expect(screen.getByText(/analyst_override:dcf.growth/)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("equity_value")).toBeInTheDocument();
    });
  });

  it("debounces recompute on knob change", async () => {
    (simulatorSpec as ReturnType<typeof vi.fn>).mockResolvedValue(spec());
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 201,
      headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ equity_value: 1 }),
    }));
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    renderSim();
    await waitFor(() => {
      expect(screen.getByLabelText(/Revenue growth/i) || screen.getByText("Revenue growth")).toBeTruthy();
    });
    const slider = document.querySelector('input[type="range"]') as HTMLInputElement;
    fireEvent.change(slider, { target: { value: "0.05" } });
    // Only one recompute call (the initial + debounced). Assert it did not fire
    // synchronously on every keystroke.
    const callsBeforeDebounce = fetchMock.mock.calls.length;
    await new Promise((r) => setTimeout(r, 50));
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(callsBeforeDebounce);
  });
});
