import { render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { forecastMeasure } from "../report/forecastData";
import { textWidth } from "../report/overview/chartText";
import { LeveragePath, type PathSchedule } from "./ForecastPath";

afterEach(() => {
  vi.unstubAllGlobals();
});

const NET = "Net leverage (net debt / Adj EBITDA)";
const noSchedule: PathSchedule = { years: [], offAxis: [] };
const cols = (group: string, labels: string[]) => labels.map((label) => ({ label, group }));

const PERIODS = [
  ...cols("Fiscal year", ["FY2021", "FY2022", "FY2023", "FY2024"]),
  ...cols("Last twelve months", ["LTM FY2024", "Prior LTM"]),
  ...cols("Base case", ["FY2025E", "FY2026E", "FY2027E", "FY2028E", "FY2029E", "FY2030E"]),
];

/** Axis labels grouped by the row (y) they are drawn on, each row left to right. */
function byRow(nodes: Element[]) {
  const rows = new Map<string, Element[]>();
  for (const node of nodes) {
    const y = node.getAttribute("y") ?? "";
    rows.set(y, [...(rows.get(y) ?? []), node]);
  }
  return [...rows.values()];
}

function drawAt(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: (entries: unknown[]) => void) {}
      observe() {
        this.callback([{ contentRect: { width } }]);
      }
      disconnect() {}
    },
  );
  const measure = forecastMeasure(
    {
      cashflow: {
        columns: PERIODS,
        rows: [
          {
            label: NET,
            band: "Leverage",
            kind: "multiple",
            total: false,
            cells: PERIODS.map((_, at) => ({
              status: "value",
              exact: String(6 - at / 4),
              display: `${String(6 - at / 4)}x`,
            })),
          },
        ],
      },
    },
    /^Net leverage\b/,
    /net debt \/ Adj EBITDA/,
  );
  return render(
    <LeveragePath measure={measure} group="Base case" caseName="Base case" schedule={noSchedule} />,
  );
}

// Chart widths the page gives at 1024, 1280 and 1440 px (the tile is eight of twelve columns).
for (const [page, width] of [
  [1024, 520],
  [1280, 680],
  [1440, 780],
] as const) {
  it(`S3-T12 draws every column's period label, clear of its neighbours, at ${String(page)} px`, () => {
    const { container } = drawAt(width);
    const svg = container.querySelector("svg[role='img']");
    const nodes = [...container.querySelectorAll("text[data-axis-period]")];
    expect(nodes).toHaveLength(PERIODS.length);
    for (const node of nodes) expect(node.textContent).not.toBe("");
    const rows = byRow(nodes);
    for (const row of rows) {
      row.slice(1).forEach((b, at) => {
        const a = row[at];
        if (!a) throw new Error("no neighbour");
        const need = (textWidth(a.textContent, "mono") + textWidth(b.textContent, "mono")) / 2 + 6;
        expect(Number(b.getAttribute("x")) - Number(a.getAttribute("x"))).toBeGreaterThanOrEqual(
          need,
        );
      });
    }
    // The figure still fits: every label row sits inside the drawing's height.
    const height = Number(svg?.getAttribute("height"));
    for (const node of nodes) expect(Number(node.getAttribute("y"))).toBeLessThan(height);
  });
}
