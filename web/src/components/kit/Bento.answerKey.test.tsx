// Owner ruling 2026-12-02: the kit grid is BentoGrid (§1.9.7); Tile.tsx keeps its Bento.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { BentoCard, BentoGrid } from "./Bento";

afterEach(cleanup);

it.each([null, undefined, false])("draws no card for empty content %s", (empty) => {
  const { container } = render(
    <BentoCard size="metric" title="X">
      {empty}
    </BentoCard>,
  );
  expect(container.firstChild).toBeNull();
});

it("offers no expand control on a metric card", () => {
  render(
    <BentoCard size="metric" title="Net leverage" expandable>
      1
    </BentoCard>,
  );
  expect(screen.queryByRole("button")).toBeNull();
});

it("expands and collapses a chart card", () => {
  render(
    <BentoCard size="chart" title="Maturity wall" expandable>
      chart
    </BentoCard>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Expand Maturity wall" }));
  expect(screen.getByRole("button", { name: "Collapse Maturity wall" })).toBeInTheDocument();
});

it("names the grid as a region", () => {
  render(
    <BentoGrid label="Module figures">
      <BentoCard size="table" title="T">
        t
      </BentoCard>
    </BentoGrid>,
  );
  expect(screen.getByRole("region", { name: "Module figures" })).toBeInTheDocument();
});
