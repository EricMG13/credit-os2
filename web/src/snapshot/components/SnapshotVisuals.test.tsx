import { execFileSync } from "node:child_process";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  Children,
  createElement,
  isValidElement,
  type ComponentProps,
  type ComponentType,
  type ReactElement,
} from "react";
import type * as Recharts from "recharts";
import { SnapshotApp } from "../SnapshotApp";
import type { SnapshotPayload } from "../types";
import { makePayload } from "./payload.fixture";

// Capture the data each chart is handed, and draw it at a fixed size (jsdom has no layout).
type RechartsModule = typeof Recharts;
type LineProps = ComponentProps<typeof Recharts.Line>;
const seen = vi.hoisted(() => ({
  bar: [] as unknown[][],
  line: [] as unknown[][],
  lineSeries: [] as Partial<LineProps>[][],
  scatter: [] as unknown[][],
  barFills: [] as string[],
  barStacks: [] as { dataKey?: unknown; stackId?: unknown }[],
  pieFills: [] as string[],
}));
vi.mock("recharts", async (orig) => {
  const real = await orig<RechartsModule>();
  const spy =
    (key: "bar" | "line", Chart: ComponentType<{ data: unknown[] }>) =>
    (props: { data: unknown[]; children?: ReactElement }) => {
      seen[key].push(props.data);
      if (key === "line") {
        seen.lineSeries.push(
          Children.toArray(props.children).flatMap((child) =>
            isValidElement<Partial<LineProps>>(child) && child.type === real.Line
              ? [child.props]
              : [],
          ),
        );
      }
      for (const child of Children.toArray(props.children)) {
        if (
          key === "bar" &&
          isValidElement<{ fill?: unknown; dataKey?: unknown; stackId?: unknown }>(child)
        ) {
          if (typeof child.props.fill === "string") seen.barFills.push(child.props.fill);
          if (child.type === real.Bar && child.props.dataKey !== undefined) {
            seen.barStacks.push({ dataKey: child.props.dataKey, stackId: child.props.stackId });
          }
        }
      }
      return createElement(Chart, props);
    };
  const pieSpy =
    (Chart: ComponentType<{ children?: ReactElement }>) => (props: { children?: ReactElement }) => {
      for (const child of Children.toArray(props.children)) {
        const data = isValidElement<{ data?: { fill?: unknown }[] }>(child)
          ? child.props.data
          : undefined;
        for (const d of data ?? []) if (typeof d.fill === "string") seen.pieFills.push(d.fill);
      }
      return createElement(Chart, props);
    };
  return {
    ...real,
    ResponsiveContainer: ({ children }: { children: ReactElement }) => children,
    BarChart: spy("bar", real.BarChart as never),
    LineChart: spy("line", real.LineChart as never),
    PieChart: pieSpy(real.PieChart as never),
    ScatterChart: (props: { children?: ReactElement }) => {
      for (const child of Children.toArray(props.children)) {
        if (isValidElement<{ data?: unknown[] }>(child) && child.type === real.Scatter) {
          if (child.props.data !== undefined) seen.scatter.push(child.props.data);
        }
      }
      return createElement(real.ScatterChart as never, props);
    },
  };
});

function draw(change: (payload: SnapshotPayload) => void, mode: "edit" | "reader" = "edit") {
  const payload = makePayload();
  change(payload);
  return render(
    <SnapshotApp
      payload={payload}
      initialAnalyst={{ ...ANALYST, initialMode: mode }}
      pristineDocHtml="<html></html>"
    />,
  );
}

function must<T>(value: T | undefined): T {
  if (value === undefined) throw new Error("Expected value");
  return value;
}

const ANALYST = {
  schema: "credit-snapshot-analyst/1",
  initialMode: "edit",
  thesis: "",
  analystName: "",
  reviewDate: "2026-12-02",
  portfolios: {},
  inputs: {},
  evMultiple: null,
  equityValue: null,
  assumptions: {
    base: { deltas: {}, cashSweep: false },
    downside: { deltas: {}, cashSweep: false },
  },
  manualOverrides: {},
} as const;

afterEach(() => {
  window.history.replaceState(null, "", window.location.pathname);
});

const period = (id: string, group: SnapshotPayload["model"]["periods"][number]["group"]) => ({
  id,
  label: id,
  compactLabel: id,
  group,
  endDate: null,
  yearIndex: null,
});
const cell = (value: string | null) => ({
  value,
  display: value ?? "",
  traceId: null,
  reason: null,
});

function withLeverage(payload: SnapshotPayload, basis: "adj_ebitda" | "structuring_ebitda") {
  const label =
    basis === "structuring_ebitda" ? "Net leverage on Structuring EBITDA" : "Net leverage";
  payload.model.forecastEngine = { ...payload.model.forecastEngine, ebitda_basis: basis };
  payload.model.periods = [
    period("fy25", "historic"),
    period("ltm", "ltm"),
    period("b1", "base"),
    period("d1", "downside"),
  ];
  payload.model.sections = [
    {
      id: "cm",
      title: "Credit metrics",
      rows: [
        {
          id: "nl",
          label,
          display: label,
          style: "",
          groupParentId: null,
          editable: false,
          formatKind: "multiple",
          unit: null,
          cells: { fy25: cell("4.8"), ltm: cell("4.6"), b1: cell("4.2"), d1: cell("5.1") },
        },
      ],
    },
  ];
}

const toTable = (region: string) => {
  fireEvent.click(
    within(screen.getByRole("region", { name: region })).getByRole("button", { name: "Table" }),
  );
};

function withLeverageGap(payload: SnapshotPayload) {
  withLeverage(payload, "adj_ebitda");
  payload.model.periods = [
    period("FY25", "base"),
    period("FY26", "base"),
    period("FY27", "base"),
    period("d1", "downside"),
    period("d2", "downside"),
    period("d3", "downside"),
  ];
  const row = must(payload.model.sections[0]?.rows[0]);
  row.cells = {
    FY25: cell("4.2"),
    FY26: cell(null),
    FY27: { ...cell("3.6"), traceId: "t.profile" },
    d1: cell("5.1"),
    d2: cell(null),
    d3: cell("6.0"),
  };
}

describe("LeverageChart", () => {
  it.each(["reader", "print"] as const)(
    "omits unwritten Downside from the historical figure in %s",
    (view) => {
      draw(
        (payload) => {
          withLeverage(payload, "adj_ebitda");
          payload.model.periods = payload.model.periods.filter(
            ({ group }) => group === "historic" || group === "ltm",
          );
        },
        view === "reader" ? "reader" : "edit",
      );
      if (view === "print") {
        act(() => {
          window.dispatchEvent(new Event("beforeprint"));
        });
      }
      const chart = within(screen.getByRole("region", { name: "Net leverage" }));
      expect(seen.line.at(-1)).toMatchObject([
        { periodId: "fy25", baseNetLeverage: 4.8 },
        { periodId: "ltm", baseNetLeverage: 4.6 },
      ]);
      expect.soft(chart.queryByText("Downside", { exact: true })).toBeNull();
      expect(must(seen.lineSeries.at(-1)).map(({ dataKey }) => dataKey)).toEqual([
        "baseNetLeverage",
      ]);
    },
  );

  it("fills the Base marker and leaves the Downside marker hollow beside a gap", () => {
    draw(withLeverageGap, "reader");
    const series = must(seen.lineSeries.at(-1));
    const base = must(series.find(({ dataKey }) => dataKey === "baseNetLeverage"));
    const downside = must(series.find(({ dataKey }) => dataKey === "downsideNetLeverage"));
    expect(base.stroke).toEqual(expect.any(String));
    expect(base.dot).toMatchObject({ fill: base.stroke });
    expect(downside.dot).toMatchObject({ fill: "none" });
  });

  it("breaks each series at the written gap while keeping its period and provenance", () => {
    draw(withLeverageGap);
    const chart = screen.getByRole("region", { name: "Net leverage" });
    expect(seen.line.at(-1)).toEqual([
      {
        periodId: "FY25",
        compactLabel: "FY25",
        baseNetLeverage: 4.2,
        downsideNetLeverage: 5.1,
        traceId: null,
      },
      {
        periodId: "FY26",
        compactLabel: "FY26",
        baseNetLeverage: null,
        downsideNetLeverage: null,
        traceId: null,
      },
      {
        periodId: "FY27",
        compactLabel: "FY27",
        baseNetLeverage: 3.6,
        downsideNetLeverage: 6,
        traceId: "t.profile",
      },
    ]);
    toTable("Net leverage");
    const rows = within(within(chart).getByRole("table")).getAllByRole("row");
    expect(rows.map((row) => Array.from(row.children, (cell) => cell.textContent))).toEqual([
      ["Period", "Base", "Downside"],
      ["FY25", "4.2", "5.1"],
      ["FY26", "–", "–"],
      ["FY27", "3.6", "6"],
    ]);
    fireEvent.click(within(chart).getByRole("button", { name: "Trace Net leverage (source)" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Business profile");

    const series = must(seen.lineSeries.at(-1));
    expect(series.map((line) => line.name)).toEqual(["Base", "Downside"]);
    expect(series.map((line) => line.connectNulls ?? false)).toEqual([false, false]);
    expect(series.map((line) => Boolean(line.strokeDasharray))).toEqual([false, true]);
  });

  it("identifies Base and Downside in the Figure shown in Reader", () => {
    draw(withLeverageGap, "reader");
    const chart = within(screen.getByRole("region", { name: "Net leverage" }));
    expect(chart.getByText("Base", { exact: true })).toBeVisible();
    expect(chart.getByText("Downside", { exact: true })).toBeVisible();
  });

  it("identifies Base and Downside in print even when Edit was showing the Table", () => {
    draw(withLeverageGap);
    toTable("Net leverage");
    act(() => {
      window.dispatchEvent(new Event("beforeprint"));
    });
    const chart = within(screen.getByRole("region", { name: "Net leverage" }));
    expect(chart.queryByRole("table")).toBeNull();
    expect(chart.getByText("Base", { exact: true })).toBeVisible();
    expect(chart.getByText("Downside", { exact: true })).toBeVisible();
  });

  it("names the basis and lists every period in the table", () => {
    draw((p) => {
      withLeverage(p, "structuring_ebitda");
    });
    const panel = screen.getByRole("region", { name: /Net leverage/ });
    expect(panel).toHaveTextContent("(on Structuring EBITDA)");
    toTable(panel.getAttribute("aria-label") ?? "");
    const table = screen.getByRole("table", { name: /by period/ });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    expect(table).toHaveTextContent("5.1");
    expect(within(panel).getByRole("button", { name: "Table" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("says so when no series exists, with no zeros", () => {
    draw(() => undefined);
    expect(screen.getByText("Net leverage series unavailable")).toBeInTheDocument();
  });

  it("C-M1: shows What-if badge on LeverageChart only when liveSeries is active, in Edit and Reader modes", () => {
    const view = draw((p) => {
      withLeverage(p, "adj_ebitda");
    });
    expect(
      within(screen.getByRole("region", { name: /Net leverage/ })).queryByText("What-if"),
    ).toBeNull();
    view.unmount();

    const payload = makePayload();
    withLeverage(payload, "adj_ebitda");
    const modified = {
      ...ANALYST,
      assumptions: {
        ...ANALYST.assumptions,
        base: { deltas: { revenueGrowthPp: [2] }, cashSweep: false },
      },
      manualOverrides: { "nl:b1": 3.9 },
    };
    const { rerender } = render(
      <SnapshotApp payload={payload} initialAnalyst={modified} pristineDocHtml="<html></html>" />,
    );
    expect(
      within(screen.getByRole("region", { name: /Net leverage/ })).getByText("What-if"),
    ).toHaveClass("bg-pastel-amber-fill", "text-pastel-amber-ink");
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(
      within(screen.getByRole("region", { name: /Net leverage/ })).getByText("What-if"),
    ).toBeInTheDocument();
    rerender(
      <SnapshotApp
        payload={payload}
        initialAnalyst={{ ...modified, initialMode: "reader" }}
        pristineDocHtml="<html></html>"
      />,
    );
    expect(
      within(screen.getByRole("region", { name: /Net leverage/ })).getByText("What-if"),
    ).toBeInTheDocument();
  });
});

describe("EbitdaBridgeChart", () => {
  const bridge = (p: SnapshotPayload) => {
    p.ebitdaBridge = {
      ...p.ebitdaBridge,
      reported: "100",
      realisedAddBacks: [
        { label: "Restructuring", value: "20" },
        { label: "Disposal", value: "-5" },
      ],
      adjEbitda: "115",
      unrealisedAddBacks: [{ label: "Synergies", value: "30" }],
      unclassifiedAddBacks: [],
      structuringEbitda: "145",
    };
  };

  it("keeps unrealised add-backs apart from Adj. EBITDA", () => {
    draw(bridge);
    const panel = screen.getByRole("region", { name: /EBITDA bridge/ });
    toTable("EBITDA bridge");
    const table = within(panel).getByRole("table");
    expect(table).toHaveTextContent("Reported EBITDA");
    expect(table).toHaveTextContent("Adj. EBITDA");
    expect(table).not.toHaveTextContent("Synergies");
    expect(within(panel).getByText("Unrealised: Synergies")).toBeInTheDocument();
    expect(within(panel).getByText("Structuring EBITDA")).toBeInTheDocument();
  });

  it("shows the gap reason, not zero bars", () => {
    draw((p) => {
      p.ebitdaBridge = { ...p.ebitdaBridge, gapReason: "No bridge in the handoff" };
    });
    expect(screen.getByText("No bridge in the handoff")).toBeInTheDocument();
  });
});

describe("BusinessMixCard", () => {
  const long = "A".repeat(300);
  it("edits full prose without clamping and toggles mix in Edit mode", () => {
    draw((p) => {
      p.narrative = {
        ...p.narrative,
        businessDescription: { value: long, traceId: "t.profile" },
        segmentMix: [
          { label: "Fixed", value: "60", traceId: "t.profile" },
          { label: "Mobile", value: "40", traceId: "t.profile" },
        ],
        geoMix: [{ label: "UK", value: "100", traceId: "t.profile" }],
      };
    });
    const w = within(screen.getByRole("region", { name: "Business and revenue mix" }));
    expect(w.queryByRole("button", { name: /More|Less/ })).toBeNull();
    const box = w.getByRole("textbox", { name: "Business description" });
    expect(box).toHaveValue(long);
    fireEvent.change(box, { target: { value: "Updated description" } });
    expect(box).toHaveValue("Updated description");
    fireEvent.click(w.getByRole("button", { name: "Reset Business description to run value" }));
    expect(box).toHaveValue(long);
    expect(w.getByText("Fixed")).toBeInTheDocument();
    fireEvent.click(w.getByRole("button", { name: "Geography" }));
    expect(w.getByText("UK")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(w.queryByRole("textbox")).toBeNull();
    expect(w.queryAllByRole("button")).toHaveLength(0);
    for (const t of [long, "By segment", "By geography", "Fixed", "UK"]) {
      expect(w.getByText(t)).toBeInTheDocument();
    }
  });

  it("draws no donut when there is no mix", () => {
    const { container } = draw(() => undefined);
    expect(screen.getByRole("region", { name: "Business and revenue mix" })).toBeInTheDocument();
    expect(container.querySelector(".recharts-pie")).toBeNull();
    expect(screen.queryByRole("button", { name: "Segment" })).toBeNull();
  });
});

describe("MaturityWallChart", () => {
  it("shows year by seniority amounts, and an empty message with none", () => {
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2028", seniority: "Senior", amount: "500" },
          { year: "2027", seniority: "Senior", amount: "200" },
          { year: "2027", seniority: "Second lien", amount: "50" },
        ],
      };
    });
    toTable("Maturity wall");
    const table = screen.getByRole("table", { name: /Maturity wall/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("202720050");
    expect(rows[2]).toHaveTextContent("2028500");
  });

  it("is empty cleanly", () => {
    draw(() => undefined);
    expect(screen.getByText("No maturities recorded")).toBeInTheDocument();
  });

  it("G-M2: groups stackId by currency, shows native-currency note, and uses dash (not 0) for absent cells", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2027", seniority: "Senior secured (USD)", amount: "200" },
          { year: "2027", seniority: "Senior unsecured (USD)", amount: "100" },
          { year: "2028", seniority: "Senior secured (EUR)", amount: "300" },
          { year: "2029", seniority: "Senior secured (USD)", amount: "0" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (USD)", stackId: "USD" },
      { dataKey: "Senior unsecured (USD)", stackId: "USD" },
      { dataKey: "Senior secured (EUR)", stackId: "EUR" },
    ]);
    expect(screen.getByText("Shown in native currency (unconverted).")).toBeInTheDocument();
    const chartRows = seen.bar.at(-1) as Record<string, unknown>[];
    expect(chartRows.find((r) => r["year"] === "2027")?.["Senior secured (EUR)"]).toBeUndefined();
    toTable("Maturity wall");
    const table = screen.getByRole("table", { name: /Maturity wall/ });
    const rows = within(table).getAllByRole("row");
    expect(
      within(rows[1] as HTMLElement)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["2027", "200", "100", "–"]);
    expect(
      within(rows[2] as HTMLElement)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["2028", "–", "–", "300"]);
    expect(
      within(rows[3] as HTMLElement)
        .getAllByRole("cell")
        .map((c) => c.textContent),
    ).toEqual(["2029", "0", "–", "–"]);
  });

  it("R2-L1: splits stackId and shows note for non-ISO, qualified, nested-paren, and unstated currency suffixes", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2027", seniority: "Senior secured (US$)", amount: "200" },
          { year: "2027", seniority: "Senior unsecured (US$)", amount: "50" },
          { year: "2027", seniority: "Notes (€)", amount: "100" },
          { year: "2028", seniority: "Term loan (USD millions)", amount: "150" },
          { year: "2028", seniority: "Bridge (GBP (millions))", amount: "120" },
          { year: "2029", seniority: "Other (currency not stated)", amount: "80" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (US$)", stackId: "US$" },
      { dataKey: "Senior unsecured (US$)", stackId: "US$" },
      { dataKey: "Notes (€)", stackId: "€" },
      { dataKey: "Term loan (USD millions)", stackId: "USD millions" },
      { dataKey: "Bridge (GBP (millions))", stackId: "GBP (millions)" },
      { dataKey: "Other (currency not stated)", stackId: "currency not stated" },
    ]);
    expect(screen.getByText("Shown in native currency (unconverted).")).toBeInTheDocument();
  });

  it("R2-L1: keeps stackId 'm' and hides note on single-currency wall when one ranking has parentheses", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    const view = draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2027", seniority: "Senior secured (1L)", amount: "200" },
          { year: "2027", seniority: "Senior unsecured", amount: "100" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (1L)", stackId: "m" },
      { dataKey: "Senior unsecured", stackId: "m" },
    ]);
    expect(screen.queryByText("Shown in native currency (unconverted).")).toBeNull();
    view.unmount();

    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWall: [
          { year: "2027", seniority: "Senior secured (DIP)", amount: "200" },
          { year: "2027", seniority: "Senior unsecured", amount: "100" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (DIP)", stackId: "m" },
      { dataKey: "Senior unsecured", stackId: "m" },
    ]);
    expect(screen.queryByText("Shown in native currency (unconverted).")).toBeNull();
  });

  it("ICS-D1: keeps stackId 'm' and hides note when maturityWallMixed is false even if all rankings carry parenthetical qualifiers", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWallMixed: false,
        maturityWall: [
          {
            year: "2029",
            seniority: "Senior secured (first lien)",
            amount: "200",
            currency: "GBP",
          },
          {
            year: "2030",
            seniority: "Senior secured (second lien)",
            amount: "100",
            currency: "GBP",
          },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (first lien)", stackId: "m" },
      { dataKey: "Senior secured (second lien)", stackId: "m" },
    ]);
    expect(screen.queryByText("Shown in native currency (unconverted).")).toBeNull();
  });

  it("ICS-D1: stacks by explicit bucket currency and shows note when maturityWallMixed is true", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWallMixed: true,
        maturityWall: [
          { year: "2031", seniority: "Senior secured (USD)", amount: "600", currency: "USD" },
          { year: "2031", seniority: "Bridge (first lien)", amount: "100", currency: "USD" },
          { year: "2032", seniority: "Senior unsecured (EUR)", amount: "500", currency: "EUR" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured (USD)", stackId: "USD" },
      { dataKey: "Bridge (first lien)", stackId: "USD" },
      { dataKey: "Senior unsecured (EUR)", stackId: "EUR" },
    ]);
    expect(screen.getByText("Shown in native currency (unconverted).")).toBeInTheDocument();
  });

  it("I4: fails closed to multi-currency when explicit bucket currencies conflict despite maturityWallMixed: false", () => {
    seen.bar.length = 0;
    seen.barStacks.length = 0;
    draw((p) => {
      p.capitalStructure = {
        ...p.capitalStructure,
        maturityWallMixed: false,
        maturityWall: [
          { year: "2031", seniority: "Senior secured", amount: "400", currency: "USD" },
          { year: "2032", seniority: "Senior unsecured", amount: "300", currency: "EUR" },
        ],
      };
    });
    expect(seen.barStacks).toEqual([
      { dataKey: "Senior secured", stackId: "USD" },
      { dataKey: "Senior unsecured", stackId: "EUR" },
    ]);
    expect(screen.getByText("Shown in native currency (unconverted).")).toBeInTheDocument();
  });
});

describe("CapitalStructureTable", () => {
  const capital = (p: SnapshotPayload) => {
    p.capitalStructure = {
      ...p.capitalStructure,
      unit: "USD millions",
      evComparable: true,
      ltmAdjEbitda: "100",
      netDebt: "400",
      totalDebt: "450",
      cash: "50",
      financeLeases: "10",
      instruments: [
        {
          id: "tla",
          name: "Term loan A",
          currency: "USD",
          couponMargin: "S+300",
          spreadBps: "300",
          maturity: "2029",
          outstanding: "300",
          structuringMultiple: null,
          multiple: "3.0x",
          figi: null,
          facilityRatings: "B1",
          bid: null,
          ask: null,
          proposedCode: null,
          proposedName: null,
          status: "Held",
          evShareComparable: true,
          traceId: "t.profile",
        },
      ],
    };
  };
  const field = (name: string) => screen.getByRole("textbox", { name });
  const tableRegion = () => screen.getByRole("region", { name: "Capital structure table" });

  it("solves from an EV multiple, then from equity, and clears", () => {
    draw(capital);
    const table = tableRegion();
    for (const label of [
      "Finance leases",
      "Total debt",
      "Cash",
      "Net debt",
      "Equity (implied)",
      "Enterprise value",
    ]) {
      expect(within(table).getByRole("rowheader", { name: label })).toBeInTheDocument();
    }
    expect(table).toHaveTextContent("–");
    fireEvent.change(field("EV multiple (x)"), { target: { value: "8" } });
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("800");
    expect(within(table).getByRole("row", { name: /Equity \(implied\)/ })).toHaveTextContent("400");
    expect(within(table).getByRole("row", { name: /Term loan A/ })).toHaveTextContent("37.5%");
    fireEvent.change(field("Equity value"), { target: { value: "600" } });
    expect(field("EV multiple (x)")).toHaveValue("");
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("10x");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
    expect(within(table).getByRole("row", { name: /Term loan A/ })).not.toHaveTextContent("%");
  });

  it("leaves a missing facility multiple as a dash and takes FIGI and quotes in Edit mode", () => {
    draw(capital);
    const row = within(tableRegion()).getByRole("row", { name: /Term loan A/ });
    expect(row).toHaveTextContent("3.0x");
    fireEvent.change(field("FIGI Term loan A"), { target: { value: "BBG000" } });
    expect(field("FIGI Term loan A")).toHaveValue("BBG000");
    expect(field("Bid Term loan A")).toBeInTheDocument();
  });

  it("is static in Reader mode, omits empty EV bar, and drops trailing Trace column", () => {
    const view = draw(capital, "edit");
    const lastCell = () =>
      within(within(tableRegion()).getByRole("row", { name: /Total debt/ }))
        .getAllByRole("cell")
        .at(-1);
    expect(within(tableRegion()).getAllByRole("columnheader")).toHaveLength(14);
    expect(lastCell()).toHaveAttribute("colspan", "5");
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    const cap = screen.getByRole("region", { name: "Capital structure (USD millions)" });
    expect(within(cap).queryByRole("textbox")).toBeNull();
    expect(within(cap).queryByRole("button", { name: "Clear" })).toBeNull();
    expect(within(cap).queryByText(/EV multiple|Equity value/)).toBeNull();
    expect(within(cap).queryByTestId("implied-multiple")).toBeNull();
    expect(within(cap).getAllByRole("columnheader")).toHaveLength(13);
    expect(lastCell()).toHaveAttribute("colspan", "4");
    view.unmount();

    const p = makePayload();
    capital(p);
    const readerEv = { ...ANALYST, initialMode: "reader" as const, evMultiple: 8 };
    render(<SnapshotApp payload={p} initialAnalyst={readerEv} pristineDocHtml="<html></html>" />);
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("8x");
    expect(screen.getByText("EV multiple (x)")).toBeInTheDocument();
  });

  it("ICS-10: edits CapStructure terms, locks totals/%EV, and keeps proposedName", () => {
    draw((p) => {
      capital(p);
      const base = must(p.capitalStructure.instruments[0]);
      p.capitalStructure.instruments = [
        { ...base, bid: "99.0", ask: "100.0", proposedName: "Hold", status: "" },
      ];
    });
    for (const pair of (
      "Instrument Term loan A=Term loan A|Currency Term loan A=USD|Maturity Term loan A=2029|" +
      "Coupon / margin Term loan A=S+300|Spread (bps) Term loan A=300|Bid Term loan A=99.0|" +
      "Facility rating Term loan A=B1|Ask Term loan A=100.0|Status Term loan A="
    ).split("|")) {
      const [label = "", value = ""] = pair.split("=");
      expect(field(label)).toHaveValue(value);
    }
    const row = within(tableRegion()).getByRole("row", { name: /Term loan A/ });
    const cells = within(row).getAllByRole("cell");
    for (const i of [4, 5, 6, 7]) expect(within(must(cells[i])).queryByRole("textbox")).toBeNull();
    expect(row).toHaveTextContent("Hold");
    expect(row.textContent).not.toMatch(/·\s*$/u);
    for (const [n, v] of [
      ["Instrument Term loan A", "TL A New"],
      ["Currency Term loan A", "EUR"],
      ["Spread (bps) Term loan A", "350"],
      ["Status Term loan A", "Owned"],
    ] as const) {
      fireEvent.change(field(n), { target: { value: v } });
    }
    fireEvent.click(screen.getByRole("button", { name: /Reset Currency Term loan A/ }));
    expect(field("Currency Term loan A")).toHaveValue("USD");
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    const readerRow = within(tableRegion()).getByRole("row", { name: /TL A New/ });
    for (const text of ["USD", "350", "Hold · Owned"]) expect(readerRow).toHaveTextContent(text);
  });

  it("wraps long capital structure instrument names and preserves the edited label in Reader", () => {
    const original = "January 2029 subordinated fixed-rate notes";
    const edited = "January 2029 subordinated fixed-rate notes, second tranche";
    draw((p) => {
      capital(p);
      p.capitalStructure.instruments = [
        { ...must(p.capitalStructure.instruments[0]), name: original },
      ];
    });
    const instrument = field(`Instrument ${original}`);
    expect(instrument.tagName).toBe("TEXTAREA");
    expect(instrument).toHaveValue(original);
    fireEvent.change(instrument, { target: { value: edited } });
    fireEvent.change(instrument, { target: { value: `${original},\nsecond tranche` } });
    expect(instrument).toHaveValue(edited);
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(within(tableRegion()).getByRole("rowheader", { name: edited })).toBeInTheDocument();
  });

  it("SW-5: marks Clear button with snap-no-print in Edit mode", () => {
    draw(capital);
    expect(screen.getByRole("button", { name: "Clear" })).toHaveClass("snap-no-print");
  });

  it("SW-1: catches RangeError on extreme EV multiple without crashing and recovers", () => {
    draw(capital);
    fireEvent.change(field("EV multiple (x)"), { target: { value: "1e308" } });
    expect(screen.getByRole("alert")).toHaveTextContent(/out of range/i);
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
    const table = tableRegion();
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("–");
    fireEvent.change(field("EV multiple (x)"), { target: { value: "8" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("800");
  });

  it("SW-1: catches RangeError on overflowing Equity value with positive net debt", () => {
    draw((p) => {
      capital(p);
      p.capitalStructure.netDebt = "1e308";
    });
    fireEvent.change(field("Equity value"), { target: { value: "1e308" } });
    expect(screen.getByRole("alert")).toHaveTextContent(/out of range/i);
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
  });

  it("H-3: omits % EV for an incompatible-currency tranche while keeping comparable rows and totals", () => {
    draw((p) => {
      capital(p);
      const baseInst = p.capitalStructure.instruments[0];
      if (baseInst === undefined) throw new Error("fixture");
      p.capitalStructure.instruments = [
        baseInst,
        {
          ...baseInst,
          id: "eur-notes",
          name: "Senior notes EUR",
          currency: "EUR",
          outstanding: "200",
          evShareComparable: false,
        },
      ];
    });
    fireEvent.change(field("EV multiple (x)"), { target: { value: "8" } });
    const table = tableRegion();
    expect(within(table).getByRole("row", { name: /Term loan A/ })).toHaveTextContent("37.5%");
    const eurRow = within(table).getByRole("row", { name: /Senior notes EUR/ });
    expect(eurRow).not.toHaveTextContent("%");
    expect(within(eurRow).getAllByRole("cell")[7]).toHaveTextContent("–");
    expect(within(table).getByRole("row", { name: /Total debt/ })).toHaveTextContent("56.3%");
    expect(within(table).getByRole("row", { name: /Equity \(implied\)/ })).toHaveTextContent("50%");
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("100%");
  });

  it("H-3: omits % EV on a scale mismatch (GBP thousands vs GBP millions)", () => {
    draw((p) => {
      capital(p);
      p.capitalStructure.unit = "GBP millions";
      const baseInst = p.capitalStructure.instruments[0];
      if (baseInst === undefined) throw new Error("fixture");
      p.capitalStructure.instruments = [
        {
          ...baseInst,
          name: "GBP thousands facility",
          currency: "GBP",
          outstanding: "300000",
          evShareComparable: false,
        },
      ];
    });
    fireEvent.change(field("EV multiple (x)"), { target: { value: "8" } });
    const table = tableRegion();
    const row = within(table).getByRole("row", { name: /GBP thousands facility/ });
    expect(row).not.toHaveTextContent("%");
    expect(within(row).getAllByRole("cell")[7]).toHaveTextContent("–");
  });

  it("C-M2: disables EV solver and blanks all % EV when reporting units are missing or differ", () => {
    const payload = makePayload();
    capital(payload);
    payload.capitalStructure.evComparable = false;
    render(
      <SnapshotApp
        payload={payload}
        initialAnalyst={{ ...ANALYST, evMultiple: 8 }}
        pristineDocHtml="<html></html>"
      />,
    );
    expect(screen.getByRole("textbox", { name: /EV multiple/ })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "Equity value" })).toBeDisabled();
    expect(
      screen.getByText("EV unavailable: reporting units missing or differ"),
    ).toBeInTheDocument();
    expect(screen.queryByText("EBITDA and Net debt units differ")).toBeNull();
    expect(screen.getByTestId("implied-multiple")).toHaveTextContent("–");
    const table = tableRegion();
    for (const pattern of [
      /Term loan A/,
      /Finance leases/,
      /Total debt/,
      /Equity \(implied\)/,
      /Enterprise value/,
    ]) {
      const row = within(table).getByRole("row", { name: pattern });
      expect(row).not.toHaveTextContent("%");
    }
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent("–");
    expect(within(table).getByRole("row", { name: /Equity \(implied\)/ })).toHaveTextContent("–");
  });

  it("G-M3: edits absent facility ratings in Edit mode and shows entry or dash in Reader mode", () => {
    draw((p) => {
      capital(p);
      const baseInst = p.capitalStructure.instruments[0];
      if (baseInst === undefined) throw new Error("fixture");
      p.capitalStructure.instruments = [
        { ...baseInst, facilityRatings: null },
        { ...baseInst, id: "tlb", name: "Term loan B", facilityRatings: null },
      ];
    });
    const ratingA = field("Facility rating Term loan A");
    expect(field("Facility rating Term loan B")).toBeInTheDocument();
    fireEvent.change(ratingA, { target: { value: "B2" } });
    expect(ratingA).toHaveValue("B2");
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(screen.queryByRole("textbox", { name: /Facility rating/ })).toBeNull();
    const table = tableRegion();
    expect(within(table).getByRole("row", { name: /Term loan A/ })).toHaveTextContent("B2");
    expect(within(table).getByRole("row", { name: /Term loan B/ })).toHaveTextContent("–");
  });
});

describe("RelativeValueSection", () => {
  const row = (name: string, mid: string | null = null, traceId = "t.profile") => ({
    name,
    figures: { Maturity: "2029", "3Y DM": "350", Ratings: "B2" },
    bid: null,
    ask: null,
    mid,
    traceId,
  });
  const rv = (p: SnapshotPayload) => {
    p.relativeValue = {
      ...p.relativeValue,
      hasLoans: true,
      indexRow: row("Index"),
      issuerRows: [row("Issuer TLB")],
      peerRows: Array.from({ length: 15 }, (_, i) =>
        row(`Peer ${String(i + 1)}`, i === 0 ? "99.5" : null, i === 0 ? "t.kpi" : "t.profile"),
      ),
      totalSelectedPeers: 15,
      valuationPeers: [row("Public comp")],
      marketGap: "No market data after 30 Sep",
    };
  };

  it("shows the index, issuer, top ten peers and the caption", () => {
    draw(rv);
    const table = screen.getByRole("region", { name: "Relative value table" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 1 + 1 + 10);
    expect(within(table).queryByText("Peer 11")).toBeNull();
    expect(
      screen.getByText("Showing top 10 of 15 selected peers; full set on Evidence."),
    ).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Peer 1 / })).toHaveTextContent("99.5computed");
    expect(within(table).getByRole("row", { name: /Peer 2 / })).not.toHaveTextContent("computed");
    expect(screen.getByText("No market data after 30 Sep")).toBeInTheDocument();
  });

  it("keeps valuation peers in their own table", () => {
    draw(rv);
    const peers = screen.getByRole("region", { name: "Valuation peers" });
    expect(within(peers).getByRole("textbox", { name: "Name Public comp" })).toHaveValue(
      "Public comp",
    );
    expect(
      within(screen.getByRole("region", { name: "Relative value table" })).queryByDisplayValue(
        "Public comp",
      ),
    ).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    const readerPeers = screen.getByRole("region", { name: "Valuation peers" });
    expect(within(readerPeers).getByText("Public comp")).toBeInTheDocument();
  });

  it("is absent with no market and no gap", () => {
    draw(() => undefined);
    expect(screen.queryByRole("region", { name: "Relative value" })).toBeNull();
  });

  it("SW-4: shows public valuation peers when hasLoans and hasBonds are false and marketGap is null", () => {
    draw((p) => {
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: false,
        hasBonds: false,
        indexRow: null,
        issuerRows: [],
        peerRows: [],
        totalSelectedPeers: 0,
        valuationPeers: [row("Public comp")],
        marketGap: null,
      };
    });
    expect(screen.queryByRole("region", { name: "Relative value table" })).toBeNull();
    const peers = screen.getByRole("region", { name: "Valuation peers" });
    expect(within(peers).getByRole("textbox", { name: "Name Public comp" })).toHaveValue(
      "Public comp",
    );
  });

  it.each([
    [null, false],
    ["99.0", true],
  ])("counts a saved legacy blank bid against %s only when it cleared a quote", (bid, edited) => {
    const p = makePayload();
    rv(p);
    p.relativeValue.issuerRows = [row("Issuer A")];
    p.relativeValue.peerRows = [{ ...row("Peer 1"), bid, figures: { FIGI: "F1" } }];
    p.relativeValue.totalSelectedPeers = 1;
    const initialAnalyst = {
      ...ANALYST,
      reviewDate: p.meta.asOf,
      inputs: { "bid:Peer 1:F1:1": "" },
    };
    render(
      <SnapshotApp payload={p} initialAnalyst={initialAnalyst} pristineDocHtml="<html></html>" />,
    );
    expect(screen.getByRole("textbox", { name: "Bid Peer 1" })).toHaveValue("");
    expect(Boolean(screen.queryByRole("button", { name: "Reset text edits (1)" }))).toBe(edited);
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(Boolean(screen.queryByTestId("reader-edits-disclosure"))).toBe(edited);
  });

  it("ICS-10: edits RV terms, recomputes Mid, plots scatter, and drops Trace", () => {
    seen.scatter.length = 0;
    const p = makePayload();
    rv(p);
    p.relativeValue.issuerRows = [row("Issuer A"), row("Issuer B")];
    p.relativeValue.peerRows = [
      { ...row("Peer 1", "99.5", "t.kpi"), bid: "99.0", ask: "100.0" },
      { ...row("Peer 2", null), figures: { FIGI: "F2", Maturity: "2030", "3Y DM": "400" } },
    ];
    p.relativeValue.totalSelectedPeers = 2;
    const savedBid = { ...ANALYST, inputs: { "bid:Peer 2:F2:3": "98.25" } };
    render(<SnapshotApp payload={p} initialAnalyst={savedBid} pristineDocHtml="<html></html>" />);
    const set = (name: string, value: string) => {
      fireEvent.change(screen.getByRole("textbox", { name }), { target: { value } });
    };
    const rvTable = screen.getByRole("region", { name: "Relative value table" });
    const valTable = screen.getByRole("region", { name: "Valuation peers" });
    for (const tbl of [rvTable, valTable]) {
      expect(within(tbl).getAllByRole("columnheader")).toHaveLength(9);
    }
    for (const [n, v] of [
      ["Name Index", "Index"],
      ["Name Public comp", "Public comp"],
      ["Bid Peer 2", "98.25"],
    ] as const) {
      expect(screen.getByRole("textbox", { name: n })).toHaveValue(v);
    }
    fireEvent.click(screen.getByRole("button", { name: /Reset Bid Peer 2/ }));
    expect(screen.getByRole("textbox", { name: "Bid Peer 2" })).toHaveValue("");
    expect(screen.queryByRole("button", { name: /Reset text edits/ })).toBeNull();
    const peer1Row = within(rvTable).getByRole("row", { name: /Peer 1 / });
    expect(peer1Row).toHaveTextContent("99.5computed");
    set("Ask Peer 1", "100.2");
    expect(peer1Row).toHaveTextContent("99.6computed from run bid and analyst ask");
    fireEvent.click(screen.getByRole("button", { name: /Reset Ask Peer 1/ }));
    set("Bid Peer 1", "100.1");
    expect(peer1Row).toHaveTextContent("100.05computed from analyst bid and run ask");
    set("Ask Peer 1", "100.2");
    expect(peer1Row).toHaveTextContent("100.15computed from analyst quotes");
    expect(
      within(peer1Row).getByRole("button", { name: /Trace Peer 1 run baseline/ }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    expect(within(rvTable).getByRole("row", { name: /Peer 1 / })).toHaveTextContent(
      "100.15computed from analyst quotes",
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    const editedPeer1Row = within(rvTable).getByRole("row", { name: /Peer 1 / });
    set("Ask Peer 1", "");
    expect(editedPeer1Row).not.toHaveTextContent(/99\.5|computed/);
    fireEvent.click(screen.getByRole("button", { name: /Reset Bid Peer 1/ }));
    fireEvent.click(screen.getByRole("button", { name: /Reset Ask Peer 1/ }));
    expect(editedPeer1Row).toHaveTextContent("99.5computed");
    set("Name Issuer A", "Issuer 1L");
    set("Maturity Issuer A", "31-Mar-35");
    set("3Y DM Issuer A", "510");
    expect(seen.scatter.at(-2)).toContainEqual({ x: 2035, y: 510, name: "Issuer 1L" });
    toTable("Relative value");
    const pts = screen.getByRole("table", { name: "3Y DM by maturity" });
    for (const text of ["Issuer: Issuer 1L", "2035", "510"]) expect(pts).toHaveTextContent(text);
    fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    for (const tbl of [rvTable, valTable]) {
      expect(within(tbl).getAllByRole("columnheader")).toHaveLength(8);
      expect(within(tbl).queryByRole("textbox")).toBeNull();
    }
  });
});

describe("W2b fix round 1", () => {
  it("H1: reads the real RV extract keys and plots them", () => {
    draw((p) => {
      const real = (name: string, maturity: string, dm: string) => ({
        name,
        figures: { Maturity: maturity, "Mid 3Y DM": dm, Rating: "B+" },
        bid: null,
        ask: null,
        mid: null,
        traceId: "t.profile",
      });
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: true,
        indexRow: null,
        issuerRows: [real("Northbridge A", "31-Mar-31", "425")],
        peerRows: [real("Peer A", "01-Sep-32", "375")],
        totalSelectedPeers: 1,
        valuationPeers: [],
        marketGap: null,
      };
    });
    const table = screen.getByRole("region", { name: "Relative value table" });
    const row = within(table).getByRole("row", { name: /Northbridge A/ });
    expect(within(row).getByRole("textbox", { name: "3Y DM Northbridge A" })).toHaveValue("425");
    expect(within(row).getByRole("textbox", { name: "Ratings Northbridge A" })).toHaveValue("B+");
    toTable("Relative value");
    const pts = screen.getByRole("table", { name: "3Y DM by maturity" });
    expect(within(pts).getAllByRole("row")).toHaveLength(3);
    expect(pts).toHaveTextContent("2031");
    expect(pts).toHaveTextContent("2032");
  });

  it("H2: waterfall data has no fill key and exact [low, high] ranges", () => {
    seen.bar.length = 0;
    draw((p) => {
      p.ebitdaBridge = {
        ...p.ebitdaBridge,
        reported: "-10",
        realisedAddBacks: [
          { label: "Restructuring", value: "20" },
          { label: "Disposal", value: "-5" },
        ],
        adjEbitda: "5",
        gapReason: null,
      };
    });
    const data = seen.bar.at(-1) as Record<string, unknown>[];
    expect(data.map((d) => d["range"])).toEqual([
      [-10, 0],
      [-10, 10],
      [5, 10],
      [0, 5],
    ]);
    for (const d of data) {
      expect(d).not.toHaveProperty("fill");
      expect(d).not.toHaveProperty("stroke");
    }
  });

  const evCapital = (p: SnapshotPayload, adj: string | null, structuring: string | null) => {
    p.capitalStructure = {
      ...p.capitalStructure,
      unit: "USD millions",
      ltmAdjEbitda: adj,
      ltmStructuringEbitda: structuring,
      netDebt: "400",
      instruments: [],
    };
  };

  it("M1: falls back to Structuring EBITDA, labelled, and never silently", () => {
    draw((p) => {
      evCapital(p, null, "351.2");
    });
    fireEvent.change(screen.getByRole("textbox", { name: /EV multiple/ }), {
      target: { value: "8" },
    });
    expect(screen.getByText(/EV multiple \(x, on Structuring EBITDA\)/)).toBeInTheDocument();
    const table = screen.getByRole("region", { name: "Capital structure table" });
    expect(within(table).getByRole("row", { name: /Enterprise value/ })).toHaveTextContent(
      "2,809.6",
    );
    expect(within(table).getByRole("row", { name: /Equity \(implied\)/ })).toHaveTextContent(
      "2,409.6",
    );
  });

  it("M1: disables the EV multiple input when no LTM EBITDA exists", () => {
    draw((p) => {
      evCapital(p, null, null);
    });
    expect(screen.getByRole("textbox", { name: /EV multiple/ })).toBeDisabled();
    expect(screen.getByText("LTM EBITDA unavailable")).toBeInTheDocument();
  });

  it("M2: Downside branches from the LTM anchor and trace follows the plotted cell", () => {
    seen.line.length = 0;
    draw((p) => {
      withLeverage(p, "adj_ebitda");
      const row = p.model.sections[0]?.rows[0];
      if (row === undefined) throw new Error("fixture");
      row.cells = { ...row.cells, b1: { ...cell("4.2"), traceId: "t.kpi" } };
    });
    const data = seen.line.at(-1) as { periodId: string; downsideNetLeverage: number | null }[];
    expect(data.find((d) => d.periodId === "ltm")?.downsideNetLeverage).toBe(4.6);
    const panel = screen.getByRole("region", { name: /Net leverage/ });
    expect(
      within(panel).getByRole("button", { name: /Trace Net leverage.*\(source\)/ }),
    ).toHaveAttribute("data-trace-state", "source");
  });

  it("M3: two tranches of one company keep separate quotes and keys", () => {
    draw((p) => {
      const tranche = (i: number) => ({
        name: "Cobalt Freight plc",
        figures: { Maturity: "2029", "3Y DM": "350", FIGI: `F${String(i)}` },
        bid: null,
        ask: null,
        mid: null,
        traceId: "t.profile",
      });
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: true,
        indexRow: null,
        issuerRows: [],
        peerRows: [tranche(1), tranche(2)],
        totalSelectedPeers: 2,
        valuationPeers: [],
        marketGap: null,
      };
    });
    const bids = screen.getAllByRole("textbox", { name: "Bid Cobalt Freight plc" });
    fireEvent.change(bids[0] as HTMLElement, { target: { value: "98" } });
    expect(bids[1]).toHaveValue("");
  });

  it("L2: no empty relative value table when only valuation peers exist", () => {
    draw((p) => {
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: false,
        hasBonds: true,
        indexRow: null,
        issuerRows: [],
        peerRows: [],
        totalSelectedPeers: 0,
        valuationPeers: [
          {
            name: "Public comp",
            figures: {},
            bid: null,
            ask: null,
            mid: null,
            traceId: "t.profile",
          },
        ],
        marketGap: null,
      };
    });
    expect(screen.queryByRole("region", { name: "Relative value table" })).toBeNull();
    expect(screen.getByRole("region", { name: "Valuation peers" })).toBeInTheDocument();
  });

  it("L3: external analyst state shows in the field, no trailing separator, totals formatted", () => {
    const { container } = render(
      <SnapshotApp
        payload={(() => {
          const p = makePayload();
          evCapital(p, "100", null);
          p.capitalStructure.totalDebt = "1450";
          p.capitalStructure.instruments = [
            {
              id: "x",
              name: "Bond X",
              currency: "USD",
              couponMargin: null,
              spreadBps: null,
              maturity: null,
              outstanding: "300",
              structuringMultiple: null,
              multiple: null,
              figi: null,
              facilityRatings: null,
              bid: null,
              ask: null,
              proposedCode: null,
              proposedName: "Hold",
              status: "",
              evShareComparable: true,
              traceId: "t.profile",
            },
          ];
          return p;
        })()}
        initialAnalyst={{ ...ANALYST, evMultiple: 7 }}
        pristineDocHtml="<html></html>"
      />,
    );
    expect(screen.getByRole("textbox", { name: /EV multiple/ })).toHaveValue("7");
    const table = screen.getByRole("region", { name: "Capital structure table" });
    expect(within(table).getByRole("row", { name: /Bond X/ }).textContent).not.toMatch(/·\s*$/u);
    expect(within(table).getByRole("row", { name: /Total debt/ })).toHaveTextContent("1,450");
    expect(container).toBeTruthy();
  });

  it("L5: the donut drops non-positive slices and each legend row has a trace control", () => {
    draw((p) => {
      p.narrative = {
        ...p.narrative,
        segmentMix: [
          { label: "Fixed", value: "60", traceId: "t.profile" },
          { label: "Zero", value: "0", traceId: "t.profile" },
          { label: "Negative", value: "-5", traceId: "t.profile" },
        ],
        geoMix: [],
      };
    });
    const card = screen.getByRole("region", { name: "Business and revenue mix" });
    expect(within(card).queryByText("Zero")).toBeNull();
    expect(within(card).queryByText("Negative")).toBeNull();
    expect(within(card).getByRole("button", { name: /Trace Fixed/ })).toBeInTheDocument();
  });
});

const sources = import.meta.glob<string>(
  [
    "./{Leverage,EbitdaBridge,MaturityWall}Chart.tsx",
    "./{BusinessMixCard,CapitalStructureTable,RelativeValueSection}.tsx",
    "./{ChartPrimitives,EditableField}.tsx",
  ],
  { query: "?raw", import: "default", eager: true },
);

describe("colours", () => {
  it("writes no colour literal, colour function or bold weight under snapshot", () => {
    expect(Object.keys(sources)).toHaveLength(8);
    for (const text of Object.values(sources)) {
      expect(text).not.toMatch(
        /#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla|oklch)\s*\(|\bfont-bold\b/u,
      );
    }
  });
});

// Every var(--name) the Snapshot draws must resolve in the compiled stylesheet's Light :root.
const SNAPSHOT_DIR = path.resolve(import.meta.dirname, "..");
const WEB_ROOT = path.resolve(SNAPSHOT_DIR, "../..");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const full = path.join(dir, e.name);
    if (e.isDirectory()) return sourceFiles(full);
    const code = /\.(ts|tsx|css)$/u.test(e.name) && !/\.(test|fixture)\./u.test(e.name);
    return code ? [full] : [];
  });
}

// esbuild cannot load under jsdom, so the in-memory build runs in a child Node process.
const BUILD_CSS = `
import { build } from "vite";
const out = await build({
  root: process.argv[1],
  configFile: process.argv[2],
  logLevel: "silent",
  build: { write: false },
});
const css = (Array.isArray(out) ? out : [out])
  .flatMap((o) => o.output)
  .filter((i) => i.type === "asset" && i.fileName.endsWith(".css"))
  .map((i) => (typeof i.source === "string" ? i.source : Buffer.from(i.source).toString("utf8")));
process.stdout.write(css.join("\\n"));
`;

let cssCache: string | undefined;
function builtSnapshotCss(): string {
  cssCache ??= execFileSync(
    process.execPath,
    [
      "--input-type=module",
      "-e",
      BUILD_CSS,
      WEB_ROOT,
      path.join(WEB_ROOT, "vite.snapshot.config.ts"),
    ],
    { cwd: WEB_ROOT, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
  );
  return cssCache;
}

function lightRoot(): Map<string, string> {
  const css = builtSnapshotCss();
  const vars = new Map<string, string>();
  for (const block of css.matchAll(/(?:^|[{};])\s*:root(?:\s*,\s*:host)?\s*\{([^}]*)\}/gu))
    for (const decl of (block[1] ?? "").matchAll(/(--[\w-]+)\s*:\s*([^;]+)/gu))
      vars.set(decl[1] ?? "", (decl[2] ?? "").trim());
  return vars;
}

function resolves(vars: Map<string, string>, name: string): boolean {
  let current = name;
  for (let hop = 0; hop <= 8; hop++) {
    const value = vars.get(current);
    if (value === undefined || value === "") return false;
    const next = /var\(\s*(--[\w-]+)/u.exec(value)?.[1];
    if (next === undefined) return true;
    current = next;
  }
  return false;
}

// Evaluate the compiled stylesheet's single-class grid-template-columns rules at a width.
const toPx = (value: string): number =>
  Number.parseFloat(value) * (value.trim().endsWith("rem") ? 16 : 1);

function mediaApplies(prelude: string, width: number): boolean {
  const min = /min-width\s*:\s*([\d.]+(?:rem|px))/u.exec(prelude)?.[1];
  const range = /width\s*>=\s*([\d.]+(?:rem|px))/u.exec(prelude)?.[1];
  const bound = min ?? range;
  return bound !== undefined && width >= toPx(bound);
}

function gridTracks(css: string, tokens: string[], width: number): number | null {
  const wanted = new Set(tokens.map((t) => `.${t}`));
  const stack: string[] = [];
  let tracks: number | null = null;
  for (const m of css.matchAll(/([^{};]*)\{|\}|([^{};]+);?/gu)) {
    if (m[0] === "}") stack.pop();
    else if (m[1] !== undefined) stack.push(m[1].trim());
    else {
      const decl = /^\s*grid-template-columns\s*:\s*repeat\(\s*(\d+)/u.exec(m[2] ?? "");
      const selector = (stack.at(-1) ?? "").replaceAll(/\\(.)/gu, "$1");
      const medias = stack.slice(0, -1).filter((p) => p.startsWith("@media"));
      if (decl && wanted.has(selector) && medias.every((p) => mediaApplies(p, width)))
        tracks = Number(decl[1]);
    }
  }
  return tracks;
}

const tokensOf = (text: string) =>
  [...text.matchAll(/var\(\s*(--[\w-]+)/gu)].map((m) => m[1] ?? "");

describe("W12a fix round 2", () => {
  it("Risk rubric grid is 6 / 9 / 17 tracks wide at the compiled breakpoints", () => {
    const { container } = draw(() => undefined);
    const button = container.querySelector('button[aria-pressed][aria-label*="level"]');
    const grid = button?.parentElement;
    expect(grid).toBeTruthy();
    const tokens = (grid?.className ?? "").split(/\s+/u);
    const css = builtSnapshotCss();
    const widths = [639, 640, 1024, 1280, 1399, 1400, 1440, 1600];
    expect(Object.fromEntries(widths.map((w) => [w, gridTracks(css, tokens, w)]))).toEqual({
      639: 6,
      640: 9,
      1024: 9,
      1280: 9,
      1399: 9,
      1400: 17,
      1440: 17,
      1600: 17,
    });
  }, 120_000);
});

describe("W2b fix round 2", () => {
  it("F1: every colour token the Snapshot draws survives into the compiled Light :root", () => {
    const used = new Set<string>();
    for (const file of sourceFiles(SNAPSHOT_DIR)) {
      const text = readFileSync(file, "utf8");
      expect(text, file).not.toMatch(/var\(\s*--[^)]*\$\{/u);
      for (const t of tokensOf(text)) used.add(t);
    }
    seen.barFills.length = 0;
    seen.pieFills.length = 0;
    const { container } = draw((p) => {
      p.narrative.segmentMix = Array.from({ length: 9 }, (_, i) => ({
        label: `Segment ${String(i + 1)}`,
        value: String(10 + i),
        traceId: "t.profile",
      }));
      p.capitalStructure.maturityWall = Array.from({ length: 6 }, (_, i) => ({
        year: "2029",
        seniority: `Tier ${String(i + 1)}`,
        amount: "100",
      }));
    });
    const swatches = [...container.querySelectorAll("span[style]")].map(
      (el) => el.getAttribute("style") ?? "",
    );
    const rendered = [...swatches.flatMap(tokensOf), ...seen.pieFills, ...seen.barFills].flatMap(
      (f) => tokensOf(f),
    );
    expect(swatches.flatMap(tokensOf)).toHaveLength(9);
    expect(new Set(seen.pieFills).size).toBe(8);
    expect(new Set(seen.barFills).size).toBe(6);
    for (const t of rendered) used.add(t);
    const vars = lightRoot();
    expect([...used].filter((t) => !resolves(vars, t))).toEqual([]);
  }, 120_000);

  const priced = (name: string, traceId = "t.profile") => ({
    name,
    figures: { Maturity: "2029", "3Y DM": "350", Ratings: "B2" },
    bid: "99.0",
    ask: null,
    mid: "99.5",
    traceId,
  });

  it("Info 1: Mid and Bid cells are padded apart", () => {
    draw((p) => {
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: true,
        issuerRows: [priced("Issuer TLB")],
      };
    });
    const table = screen.getByRole("region", { name: "Relative value table" });
    expect(within(table).getByRole("columnheader", { name: "Mid" })).toHaveClass("text-right");
    const cells = within(within(table).getByRole("row", { name: /Issuer TLB/ })).getAllByRole(
      "cell",
    );
    expect(cells[4]).toHaveTextContent("99.5");
    expect(cells[4]).toHaveClass("px-2");
    expect(within(must(cells[5])).getByRole("textbox", { name: "Bid Issuer TLB" })).toHaveValue(
      "99.0",
    );
    expect(cells[5]).toHaveClass("px-2");
  });

  it("Info 2: a section's rows never share a React key", () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    draw((p) => {
      p.relativeValue = {
        ...p.relativeValue,
        hasLoans: true,
        indexRow: priced("Index"),
        issuerRows: [],
        peerRows: [priced("Peer 1")],
        totalSelectedPeers: 1,
      };
    });
    const logged = err.mock.calls.map((c) => String(c[0]));
    err.mockRestore();
    expect(logged.filter((m) => /same key/u.test(m))).toEqual([]);
  });
});
