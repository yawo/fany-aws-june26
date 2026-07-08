// AGENTS_29.3 rules changelog trust chip.
import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RulesChangelog } from "./RulesChangelog";

vi.mock("../lib/bff", async () => {
  const actual = await vi.importActual<typeof import("../lib/bff")>("../lib/bff");
  return { ...actual, rulesChangelog: vi.fn() };
});

import { rulesChangelog } from "../lib/bff";

const mock = (v: unknown) => (rulesChangelog as ReturnType<typeof vi.fn>).mockResolvedValue(v);

describe("RulesChangelog", () => {
  it("shows the version and the fund's own contribution", async () => {
    mock({ release_version: "1.4", total_validations: 23, your_validations: 4, engine_updates: 5, entries: [] });
    render(<RulesChangelog />);
    await waitFor(() => expect(screen.getByText("v1.4")).toBeInTheDocument());
    expect(screen.getByText(/23 practitioner validations/)).toBeInTheDocument();
    expect(screen.getByText(/4 from your fund/)).toBeInTheDocument();
  });

  it("renders nothing when there are no validations yet", async () => {
    mock({ release_version: null, total_validations: 0, your_validations: 0, engine_updates: 0, entries: [] });
    const { container } = render(<RulesChangelog />);
    await waitFor(() => expect(rulesChangelog).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
