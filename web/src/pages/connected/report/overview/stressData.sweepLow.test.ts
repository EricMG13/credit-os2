import { expect, it } from "vitest";
import { forwardPath } from "./stressData";

const value = (exact: string) => ({ status: "value", exact, display: `${exact}x` });
const column = (label: string, group: string) => ({
  label,
  group,
  start: "2025-01-01",
  end: "2025-12-31",
});

// REPORTS-Q-005: a period a case publishes twice is not drawn (the Forecast page's rule).
it("draws neither figure of a period a case publishes twice, and says so", () => {
  const path = forwardPath({
    cashflow: {
      columns: [
        column("FY2026E", "Base case"),
        column("FY2026E", "Base case"),
        column("FY2027E", "Base case"),
        column("FY2026E", "Downside case"),
      ],
      rows: [
        {
          label: "Net leverage (net debt / Adj EBITDA)",
          band: "Leverage",
          kind: "multiple",
          total: false,
          cells: [value("4.0"), value("9.0"), value("2.0"), value("5.5")],
        },
      ],
    },
  });
  if (!path) throw new Error("no path");
  expect(
    path.cases.map(({ group, points }) => [group, points.map((p) => `${p.period} ${p.display}`)]),
  ).toEqual([
    ["Base case", ["FY2027E 2.0x"]],
    ["Downside case", ["FY2026E 5.5x"]],
  ]);
  expect(path.limits.join(" ")).toContain("FY2026E");
  expect(path.limits.join(" ")).toContain("published more than once");
});
