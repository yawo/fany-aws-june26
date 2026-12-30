import { describe, expect, it } from "vitest";
import { categoryLabel, cleanMessage, findingTitle, statusLabel } from "./labels";

describe("plain-language labels", () => {
  it("humanizes flag titles", () => {
    expect(findingTitle("Flag: dso_deterioration", "dso_deterioration")).toBe(
      "Customers are paying more slowly",
    );
    expect(categoryLabel("inventory_build")).toBe("Inventory is building up");
  });
  it("humanizes tie-out check ids", () => {
    expect(findingTitle("Tie-out failed: monthly_to_annual_pl:701000:2024")).toContain(
      "monthly P&L vs annual accounts",
    );
    expect(findingTitle("Tie-out failed: monthly_to_annual_pl:701000:2024")).not.toContain("_");
  });
  it("labels statuses and cleans messages", () => {
    expect(statusLabel("not_assessed")).toBe("Not assessed");
    expect(cleanMessage("left=1 right=2 difference=1")).toContain("Workbook:");
    expect(cleanMessage("dso_deterioration detected")).not.toContain("_");
  });
});
