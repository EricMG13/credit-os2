// Answer key S3-T4a, ruling G-29 (Financial foundation cash conversion, after S7's reader).
// Northbridge synthetic run, as of 2025-03-31. Visible text and roles only; the implementer does
// not edit this file.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { cellsOf, northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

function cashConversion() {
  renderModulePage("CP-1", "Financial foundation", northbridge("CP-1"));
  return textOf(screen.getByRole("region", { name: "Cash conversion" }));
}

describe("G-29 cash conversion first level", () => {
  it("G-29 FY24: the first level reads 500 ($m), named Reported (C-D3-3)", () => {
    const text = cashConversion();
    const region = screen.getByRole("region", { name: "Cash conversion" });
    expect(text).toContain("$m");
    const bar = [...region.querySelectorAll("rect[data-bar]")].find(
      (node) => node.getAttribute("data-label") === "EBITDA (Reported)",
    );
    expect(bar?.getAttribute("data-to")).toBe("500");
    expect(text).not.toMatch(/EBITDA \(Adjusted\)\s*500/);
  });

  it("G-29 FY23: the first level reads 410 ($m), named Adjusted (C-D3-3)", () => {
    const text = cashConversion();
    const region = screen.getByRole("region", { name: "Cash conversion" });
    expect(text).toContain("410 Adjusted");
    expect(text).not.toContain("410 Reported");
    const reported410 = [...region.querySelectorAll("rect[data-bar]")].filter(
      (node) =>
        node.getAttribute("data-label") === "EBITDA (Reported)" &&
        node.getAttribute("data-to") === "410",
    );
    expect(reported410).toHaveLength(0);
  });

  it("G-29 table: one fixed first row 'EBITDA' with 410 Adjusted and 500 Reported (C-D3-3)", () => {
    cashConversion();
    const region = screen.getByRole("region", { name: "Cash conversion" });
    fireEvent.click(within(region).getByRole("button", { name: /Table/ }));
    const rows = within(within(region).getByRole("table")).getAllByRole("row");
    expect(cellsOf(rows[1] as Element)).toEqual([
      "EBITDA",
      "410 Adjusted",
      "500 Reported",
      "Level",
    ]);
  });

  it("G-29 no first level reads 'not supplied' where Reported EBITDA is written", () => {
    expect(cashConversion()).not.toMatch(/Reported EBITDA[^$]{0,40}not supplied/i);
  });

  it("G-29 no step is added to make FY24's bridge reach $275m", () => {
    expect(cashConversion()).not.toContain("$275m");
  });
});
