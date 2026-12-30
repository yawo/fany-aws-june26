import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("renders headings, tables with numeric alignment, lists and bold safely", () => {
    const { container } = render(
      <Markdown
        source={[
          "# Comptes annuels",
          "",
          "| Label | 2024 |",
          "| --- | --- |",
          "| Chiffre d'affaires | 45 600 |",
          "| EBITDA | 6 815 |",
          "",
          "- **DSO** en hausse",
          "- <script>alert(1)</script>",
        ].join("\n")}
      />,
    );
    expect(screen.getByRole("heading", { name: "Comptes annuels" })).toBeTruthy();
    const table = container.querySelector("table.md-table");
    expect(table).toBeTruthy();
    expect(screen.getByText("45 600").className).toContain("md-num");
    expect(screen.getByText("DSO").tagName).toBe("STRONG");
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText(/alert\(1\)/)).toBeTruthy();
  });
});
