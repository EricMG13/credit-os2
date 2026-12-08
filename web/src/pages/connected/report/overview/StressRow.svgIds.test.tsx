import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StressRow } from "./StressRow";
import { entry, rowProps, section, table } from "./rows.fixture";

afterEach(cleanup);

const fourPanelStress = entry(
  "CP-2A",
  [],
  [
    section(
      "T2DS.1 Scenarios",
      95,
      table(
        96,
        ["Scenario ID", "Name", "EBITDA decline s", "Cash-interest increase k"],
        [
          ["s00", "Control", "0", "0"],
          ["s01", "Cost shock", "0.1 (10%)", "0"],
        ],
      ),
    ),
    section(
      "T2DS.4 Stressed flows and metrics",
      105,
      table(
        106,
        ["Metric", "s00", "s01", "Source"],
        [
          ["Gross leverage (x)", "3.50", "Not calculated: missing debt", "Filing"],
          ["Net leverage (x)", "2.90", "3.40", "Filing"],
          ["Interest cover (x)", "4.10", "3.20", "Filing"],
          ["All-in cover (x)", "3.00", "Not calculated: missing interest", "Filing"],
        ],
      ),
    ),
  ],
);

const pathWithGap = {
  cashflow: {
    columns: [
      { label: "FY2026E", group: "Base case", start: "2025-04-01", end: "2026-03-31" },
      { label: "FY2027E", group: "Base case", start: "2026-04-01", end: "2027-03-31" },
    ],
    rows: [
      {
        band: "Credit metrics",
        label: "Net leverage (net debt / Adj EBITDA)",
        kind: "multiple",
        total: false,
        cells: [
          { exact: "2.0", display: "2.00x", reason: null, status: "value" },
          { exact: null, display: "n.m.", reason: "EBITDA is not positive", status: "na" },
        ],
      },
    ],
    limits: [],
  },
};

it("emits unique SVG pattern IDs across wrapped PanelRows and PathChart with zero duplicate DOM IDs", () => {
  const { container } = render(<StressRow {...rowProps([fourPanelStress], [pathWithGap])} />);
  const downside = screen.getByRole("region", { name: "Downside scenarios" });
  const svgs = [...downside.querySelectorAll("svg")];
  expect(svgs.length).toBeGreaterThanOrEqual(2);

  const patterns = [...container.querySelectorAll("svg pattern")];
  expect(patterns.length).toBeGreaterThanOrEqual(3);

  const ids = patterns.map((p) => p.getAttribute("id") ?? "");
  expect(ids.every((id) => id.length > 0)).toBe(true);
  expect(new Set(ids).size).toBe(ids.length);

  // Check across all elements with an id attribute in the rendered DOM.
  const allIds = [...container.querySelectorAll("[id]")].map((el) => el.getAttribute("id"));
  expect(new Set(allIds).size).toBe(allIds.length);

  // Every gap rect must point to a pattern declared inside its own SVG.
  for (const svg of container.querySelectorAll("svg")) {
    const localPatternIds = new Set(
      [...svg.querySelectorAll("pattern")].map((p) => p.getAttribute("id") ?? ""),
    );
    for (const gapRect of svg.querySelectorAll("rect[data-gap]")) {
      const fill = gapRect.getAttribute("fill") ?? "";
      const match = /^url\(#(.+)\)$/.exec(fill);
      expect(match?.[1]).toBeTruthy();
      expect(localPatternIds.has(match?.[1] ?? "")).toBe(true);
    }
  }
});
