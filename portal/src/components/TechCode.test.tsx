import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import TechCode from "./TechCode";

describe("TechCode", () => {
  it("shows the technical code muted in parentheses with a tooltip", () => {
    render(<span>Customers are paying more slowly<TechCode code="dso_deterioration" /></span>);
    const el = screen.getByText(/\(dso_deterioration\)/);
    expect(el).toHaveClass("fany-tech-code");
    expect(el).toHaveAttribute("title", "Technical code: dso_deterioration");
  });
  it("renders nothing without a code", () => {
    const { container } = render(<TechCode code={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});
