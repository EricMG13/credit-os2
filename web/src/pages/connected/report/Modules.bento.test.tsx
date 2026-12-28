import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { northbridge, renderModulePage } from "./answerKey.fixture";

afterEach(cleanup);

// G-6: a module's slots are cards in one bento grid named for the module, each sized by its slot.
it("draws the slots as cards of their declared size in a bento grid", () => {
  renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
  // The grid is not a landmark: the module header is the only region of the module's name.
  expect(screen.getAllByRole("region", { name: "Rates, FX & hedging" })).toHaveLength(1);
  const chart = screen.getByRole("button", { name: "Expand Rate sensitivity" }).closest("section");
  expect(chart).toHaveClass("col-span-12", "lg:col-span-6"); // chart: two cells wide on desktop
  expect(chart?.parentElement).toHaveClass("grid-cols-12");
});

/** The Northbridge CP-2E handoff with every cell of its hedge schedule "Not supplied: x". */
function withoutHedgeSchedule(): OutputEntry {
  const source = northbridge("CP-2E");
  const blank = (row: { line: number; cells: string[] }) => ({
    line: row.line,
    cells: row.cells.map(() => "Not supplied: x"),
  });
  const blankTables = (blocks: OutputEntry["sections"][number]["blocks"]) =>
    blocks.map((block) =>
      block.type === "table" ? { ...block, rows: block.rows.map(blank) } : block,
    );
  const sections = source.sections;
  const hedge = (heading: string) => heading === "T2F.3 - Hedge schedule";
  return {
    ...source,
    sections: sections.map((it) =>
      hedge(it.heading) ? { ...it, blocks: blankTables(it.blocks) } : it,
    ),
  };
}

const navLabels = () =>
  within(screen.getByRole("list", { name: "On this page" }))
    .getAllByRole("button")
    .map((button) => button.querySelector("span")?.textContent);

// G-5, G-6: a slot nothing fills is not drawn, so the navigator lists no dead link to it.
it("lists no navigator entry for an unfilled slot and keeps the filled slots' entries", () => {
  renderModulePage("CP-2E", "Rates, FX & hedging", withoutHedgeSchedule());
  expect(navLabels()).not.toContain("Hedge terms");
  expect(navLabels()).toContain("Rates");
  expect(screen.queryByRole("region", { name: "Hedge terms" })).toBeNull();
});

it("keeps the navigator entry of a filled slot", () => {
  renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
  expect(navLabels()).toContain("Hedge terms");
});
