// Item U: "collected" is whether the gauge reader draws at least one figure, not a count of gap rows.
import { expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { cp1Entry } from "../fixtures/load";
import { markdownHandoff } from "../lead.fixture";
import { foundationGaugeCollected } from "./Gauges";

const empty: OutputEntry = {
  selected: true,
  output: { id: "a", module: "CP-1", label: "a", href: "", sha256: "a".repeat(64) },
  sections: [],
};

it("is true when the handoff gives at least one gauge figure the reader draws", () => {
  expect(foundationGaugeCollected(cp1Entry())).toBe(true);
});

it("is false when no gauge figure is collected", () => {
  expect(foundationGaugeCollected(empty)).toBe(false);
});

it("is false when the only figure written is Undrawn facilities, which Overview draws and this card does not", () => {
  const entry = markdownHandoff(
    "CP-1",
    [
      "### Coverage data",
      "",
      "| Field | Period | Value | Unit | Basis |",
      "| --- | --- | --- | --- | --- |",
      "| undrawn committed facilities | FY2024 | 500 | USD millions | Liquidity table |",
      "",
    ].join("\n"),
  );
  expect(foundationGaugeCollected(entry)).toBe(false);
});
