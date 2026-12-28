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

function drawAt(
  width: number,
  periods: { label: string; group: string }[] = PERIODS,
  schedule: PathSchedule = noSchedule,
) {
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
        columns: periods,
        rows: [
          {
            label: NET,
            band: "Leverage",
            kind: "multiple",
            total: false,
            cells: periods.map((_, at) => ({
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
    <LeveragePath measure={measure} group="Base case" caseName="Base case" schedule={schedule} />,
  );
}

// Chart widths at 1024, 1280 and 1440 px. 480 is the replay run's width at 1024 px (as in
// ForecastPath.test.tsx); 680 and 780 are estimates, not measured from the page.
for (const [page, width] of [
  [1024, 480],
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

const LINE = 12;
const cell = (text: string, value: number | null, reason: string | null = null) => ({
  text,
  value,
  reason,
});

// With the maturity lane under the axis, extra label rows must stay above the lane's highest text
// and bar, and everything stays inside the drawing.
for (const width of [480, 520, 680]) {
  it(`S3-T12 keeps 16 axis periods clear of the maturity lane at ${String(width)} px`, () => {
    const periods = [
      ...cols("Fiscal year", ["FY2021", "FY2022", "FY2023", "FY2024"]),
      ...cols("Last twelve months", ["LTM FY2024", "Prior LTM"]),
      ...cols(
        "Base case",
        Array.from({ length: 10 }, (_, at) => `FY${String(2025 + at)}E`),
      ),
    ];
    const { container } = drawAt(width, periods, {
      years: [
        { year: 2026, label: "FY2026", key: "FY2026", cell: cell("500", 500) },
        {
          year: 2027,
          label: "FY2027",
          key: "FY2027",
          cell: cell("Not supplied: the schedule stops here", null, "the schedule stops here"),
        },
        { year: 2028, label: "FY2028", key: "FY2028", cell: cell("1,250", 1250) },
      ],
      offAxis: [],
      unit: "US$m",
    });
    const svg = container.querySelector("svg[role='img']");
    const height = Number(svg?.getAttribute("height"));
    const axis = [...container.querySelectorAll("text[data-axis-period]")];
    expect(axis).toHaveLength(periods.length);
    const axisBottom = Math.max(...axis.map((node) => Number(node.getAttribute("y"))));
    // Lane marks: text and bars drawn under the plot (the plot and its labels end at y 252).
    const tops: number[] = [];
    for (const node of svg?.querySelectorAll("text:not([data-axis-period]), rect") ?? []) {
      const y = Number(node.getAttribute("y"));
      if (!(y > 260)) continue;
      tops.push(node.tagName === "text" ? y - LINE : y);
    }
    expect(tops.length).toBeGreaterThan(0);
    expect(axisBottom + 4).toBeLessThanOrEqual(Math.min(...tops));
    // Everything is inside the SVG height.
    const bottoms = [...(svg?.querySelectorAll("text, rect, line") ?? [])].map((node) =>
      Number(node.getAttribute("y") ?? node.getAttribute("y2") ?? 0),
    );
    expect(Math.max(...bottoms)).toBeLessThanOrEqual(height);
  });
}

for (const [page, width] of [
  [1024, 480],
  [1280, 680],
  [1440, 780],
] as const) {
  it(`clears SVG probe text and wraps/staggers Not calculated and Not published without overlap or clipping at ${String(page)} px`, () => {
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
    const proto = SVGElement.prototype as unknown as { getComputedTextLength?: () => number };
    const originalMeasure = proto.getComputedTextLength;
    proto.getComputedTextLength = function (this: SVGTextElement) {
      return this.textContent.length * 6.5;
    };
    try {
      const periods = [
        ...cols("Fiscal year", ["FY2022", "FY2023", "FY2024", "FY2025"]),
        ...cols("Last twelve months", ["LTM FY2025"]),
        ...cols("Base case", ["FY2026E", "FY2027E"]),
        ...cols("Downside case", ["FY2026E", "FY2027E", "FY2028E", "FY2029E"]),
      ];
      const m = forecastMeasure(
        {
          cashflow: {
            columns: periods,
            rows: [
              {
                label: NET,
                band: "Leverage",
                kind: "multiple",
                total: false,
                cells: [
                  { status: "value", exact: "3.1", display: "3.10x" },
                  { status: "value", exact: "2.9", display: "2.90x" },
                  { status: "value", exact: "2.7", display: "2.70x" },
                  { status: "value", exact: "2.5", display: "2.50x" },
                  { status: "value", exact: "2.4", display: "2.40x" },
                  { status: "value", exact: "2.2", display: "2.20x" },
                  { status: "na", display: "n.a.", reason: "EBITDA missing" },
                  { status: "value", exact: "3.3", display: "3.30x" },
                  { status: "value", exact: "3.1", display: "3.10x" },
                  { status: "value", exact: "2.9", display: "2.90x" },
                  { status: "value", exact: "2.7", display: "2.70x" },
                ],
              },
            ],
          },
        },
        /^Net leverage\b/,
        /net debt \/ Adj EBITDA/,
      );
      const { container } = render(
        <LeveragePath measure={m} group="Base case" caseName="Base case" schedule={noSchedule} />,
      );
      const svg = container.querySelector("svg[role='img']") as SVGSVGElement;
      // Hidden width probe must never leave "Not calculated Not published" at (0,0) in SVG textContent.
      expect(svg.textContent).not.toContain("Not calculated Not published");
      const gapNodes = [...svg.querySelectorAll("text[data-label^='gap-']")];
      expect(gapNodes).toHaveLength(3);
      const boxes = gapNodes.map((node) => {
        const spans = [...node.querySelectorAll("tspan")];
        const lineTexts = spans.length ? spans.map((s) => s.textContent) : [node.textContent];
        const maxW = Math.max(...lineTexts.map((t) => t.length * 6.5));
        const x = Number(node.getAttribute("x"));
        const y = Number(node.getAttribute("y"));
        const anchor = node.getAttribute("text-anchor") ?? "middle";
        const left = anchor === "start" ? x : anchor === "end" ? x - maxW : x - maxW / 2;
        return {
          left,
          right: left + maxW,
          top: y - 12,
          bottom: y + Math.max(0, lineTexts.length - 1) * 14 + 4,
        };
      });
      for (const b of boxes) {
        expect(b.left).toBeGreaterThanOrEqual(52 - 1);
        expect(b.right).toBeLessThanOrEqual(width - 2 + 1);
      }
      for (let i = 0; i < boxes.length; i += 1) {
        for (let j = i + 1; j < boxes.length; j += 1) {
          const a = boxes[i];
          const b = boxes[j];
          if (!a || !b) continue;
          const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
          const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          expect(overlapX > 0 && overlapY > 0).toBe(false);
        }
      }
    } finally {
      if (originalMeasure) proto.getComputedTextLength = originalMeasure;
      else delete proto.getComputedTextLength;
    }
  });
}
