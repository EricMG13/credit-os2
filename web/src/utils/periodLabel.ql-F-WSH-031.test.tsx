// F-WSH-031 / T-WSH-031-B04 (D-WSH-011): a quarter or half forecast stays distinguishable from the
// actual period of the same date (docs/rulings/2026-11-30-redo-review.md D-1 writes forecasts
// FY25E; tests/fixtures/period-order-cases.json classes "Q1 2026E" and "1H26E" as forecast). No
// quarterly forecast form is ruled, so no exact string is asserted: only an E marker, and a label
// that differs from the actual's. "1Q26E" is the shape of the CP-2G rows in
// tests/test_method_scripts_cp2_triggers.py.
import { periodLabel } from "./periodLabel";

const PAIRS = [
  ["Q1 2026E", "Q1 2026"],
  ["1Q26E", "Q1 2026"],
  ["1H26E", "H1 2026"],
] as const;

describe("interim forecast periods", () => {
  it("keep a forecast marker", () => {
    const drawn = PAIRS.map(([forecast, actual]) => {
      const shown = periodLabel(forecast);
      return {
        forecast,
        shown,
        marked: /E\b/.test(shown),
        differs: shown !== periodLabel(actual),
      };
    });
    expect(drawn).toEqual(drawn.map((row) => ({ ...row, marked: true, differs: true })));
  });
});
