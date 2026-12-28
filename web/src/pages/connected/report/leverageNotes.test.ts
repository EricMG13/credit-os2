import { expect, it } from "vitest";
import type { PathNote } from "../visuals/ForecastPath";
import { withChartNotes } from "./leverageNotes";

const ROW = "Net leverage (net debt / Adj EBITDA)";
const context = (value: string) => ({
  heading: "Net leverage path",
  statement: "",
  details: [],
  notes: { gaps: [{ label: ROW, value }] },
});
const BASE = { row: ROW, case: "Base case", period: "FY2027E", reason: "Not stated." };
const gaps = (notes: PathNote[], value: string) =>
  withChartNotes(context(value), notes).notes?.gaps ?? [];

// G-8: a gap sentence is skipped only for the same row, case, period and raw reason.
it("skips a sentence whose fact the recorded gaps hold, and keeps every other", () => {
  const same: PathNote = {
    text: "Base case, FY2027E: Not stated.",
    gap: true,
    fact: BASE,
  };
  expect(gaps([same], "Not stated.: Base case \u00b7 FY2027E")).toHaveLength(1);
  // The same words on another period, another case or another row are other facts.
  const period = { ...same, fact: { ...BASE, period: "FY2028E" } };
  const other = { ...same, fact: { ...BASE, case: "Downside case" } };
  const row = { ...same, fact: { ...BASE, row: "Interest cover" } };
  for (const note of [period, other, row])
    expect(gaps([note], "Not stated.: Base case \u00b7 FY2027E")).toHaveLength(2);
});

it("keeps a schedule year that states the same words as the leverage row", () => {
  const schedule: PathNote = { text: "Debt maturing, FY2026: Not stated.", gap: true };
  expect(gaps([schedule], "Not stated.: Fiscal year \u00b7 FY2022")).toContain(schedule.text);
});

it("matches a period that carries its dates, and a history period with no case", () => {
  const history: PathNote = {
    text: "Before the forecast, FY2022: Not stated.",
    gap: true,
    fact: { row: ROW, period: "FY2022", reason: "Not stated." },
  };
  const value = "Not stated.: Fiscal year \u00b7 FY2022 (2022-01-01 to 2022-12-31)";
  expect(gaps([history], value)).toHaveLength(1);
});

it("files caveats as limitations", () => {
  const caveat: PathNote = { text: "Only the selected case is drawn.", gap: false };
  expect(withChartNotes(context("x"), [caveat]).notes?.limitations).toEqual([caveat.text]);
});
