import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { northbridge, renderModulePage } from "./answerKey.fixture";

afterEach(cleanup);

// G-6: a module's slots are cards in one bento grid named for the module, each sized by its slot.
it("draws the slots as cards of their declared size in a grid named for the module", () => {
  renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
  const grids = screen.getAllByRole("region", { name: "Rates, FX & hedging" });
  expect(grids).toHaveLength(2); // the module header and the grid
  const grid = grids[1];
  expect(grid).toHaveClass("grid-cols-12");
  const chart = screen.getByRole("button", { name: "Expand Rate sensitivity" }).closest("section");
  expect(chart).toHaveClass("col-span-8"); // chart: two cells wide
  expect(grid).toContainElement(chart);
});
