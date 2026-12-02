// Answer key T6 (Northbridge proof handoffs CP-1 and CP-4): the Overview credit gauges.
// Undrawn 450 to 400 is -11.1%, worked by hand from proof/handoffs/CP-1.md.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { proofHandoff } from "../leads/proof.fixture";
import { OverviewCreditGauges } from "./OverviewCreditGauges";
import { rowProps } from "./rows.fixture";

afterEach(cleanup);

function gauges() {
  return render(
    <OverviewCreditGauges {...rowProps([proofHandoff("CP-1"), proofHandoff("CP-4")])} />,
  );
}

it("undrawn facilities: –11.1% YoY, worse, down", () => {
  gauges();
  const root = screen.getByText("–11.1% YoY").closest<HTMLElement>("[data-tone]");
  if (!root) throw new Error("–11.1% YoY is drawn but is not a badge (no data-tone)");
  expect(root).toHaveAttribute("data-tone", "worse");
  expect(root.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", "down");
});

it("the gross leverage tile draws its value with no Warm/Hot word and no tint", () => {
  const { container } = gauges();
  // The frozen kit MetricTile draws its label in a span, so find the label by text and the tile as
  // its nearest ancestor that holds the value.
  let tile: HTMLElement | null = screen.getByText("Gross leverage").parentElement;
  while (tile && !/\d\.\d\dx/.test(tile.textContent)) tile = tile.parentElement;
  if (!tile) throw new Error("No Gross leverage tile");
  expect(tile.textContent).toMatch(/\d\.\d\dx/);
  const words = [...container.querySelectorAll("*")].filter((el) =>
    /^(Warm|Hot)$/.test(el.textContent),
  );
  expect(words).toEqual([]);
  // G-3 forbids a tint on the tile; the delta badge ([data-tone]) inside it carries its own pastel fill.
  for (const el of [tile, ...tile.querySelectorAll("*")]) {
    if (el.closest("[data-tone]")) continue;
    expect(el.getAttribute("class") ?? "").not.toMatch(/bg-pastel-.*-fill|tint/);
  }
});

// CP-4 "Chart data: covenant headroom" (proof/handoffs/CP-4.md lines 32-36) supplies Net leverage
// threshold 5.0 and current 4.2 (headroom 0.8x, the closest test by relative room), so the page
// draws the level 5.00x and the current ratio 4.20x in its notation.
it("the tightest covenant is its own element and draws the test level and the current ratio from CP-4", () => {
  const { container } = gauges();
  const covenant = container.querySelector("[data-covenant]");
  expect(covenant).not.toBeNull();
  expect(covenant?.textContent).toContain("4.20x");
  expect(covenant?.textContent).toContain("5.00x");
});

it("the tightest covenant reads – when the current ratio is not supplied", () => {
  const cp4 = proofHandoff("CP-4");
  const sections = cp4.sections.map((sec) => ({
    ...sec,
    blocks: sec.blocks.map((block) =>
      block.type === "table" &&
      block.headers.includes("Threshold") &&
      block.headers.includes("Current")
        ? {
            ...block,
            rows: block.rows.map((row) => ({
              ...row,
              cells: row.cells.map((cell, at) =>
                at === block.headers.indexOf("Current") ? "Not supplied: not stated" : cell,
              ),
            })),
          }
        : block,
    ),
  }));
  const { container } = render(
    <OverviewCreditGauges {...rowProps([proofHandoff("CP-1"), { ...cp4, sections }])} />,
  );
  const covenant = container.querySelector("[data-covenant]");
  expect(covenant).not.toBeNull();
  expect(covenant?.textContent).toContain("–");
  expect(covenant?.textContent).not.toContain("4.20x");
});
