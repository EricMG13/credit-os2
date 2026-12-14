import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry } from "../publishedReport";
import type { ReportView } from "../reportView";
import { WhatBreaks } from "./ForecastBreaks";
import { ForecastStats } from "./ForecastHeader";
import {
  readMeasure,
  cp1LiquidityFallback,
  unitsCompatible,
  writtenLiquidityFromForward,
} from "./forecastData";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const value = (exact: string) => ({ status: "value", exact, display: exact });
const LIQUIDITY = "Accessible liquidity";

function model(cells: unknown[], labels = ["FY2025E", "FY2026E", "FY2027E"]) {
  return {
    cashflow: {
      units: "USD millions",
      columns: labels.map((label) => ({ label, group: "Base case" })),
      rows: [{ label: LIQUIDITY, band: "Cash", kind: "money", total: false, cells }],
    },
  };
}

function table(line: number, headers: string[], rows: string[][]) {
  return {
    type: "table" as const,
    line,
    headers,
    rows: rows.map((cells, at) => ({ line: line + 2 + at, cells })),
  };
}

function downside(bottomLine = "The issuer withstands the cost shock."): OutputEntry {
  return {
    selected: true,
    output: {
      id: "downside",
      sha256: "a".repeat(64),
      module: "CP-2A",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      { heading: "Findings", level: 2, line: 16, blocks: [] },
      {
        heading: "Bottom line",
        level: 3,
        line: 18,
        blocks: [{ type: "text", line: 20, end: 20, text: bottomLine }],
      },
      {
        heading: "T2DS.1 Scenarios",
        level: 4,
        line: 94,
        blocks: [
          table(
            96,
            [
              "Scenario ID",
              "Name",
              "EBITDA decline s",
              "Cash-interest increase k",
              "Anchor",
              "What the assumption leaves out",
              "Category",
              "Confidence",
            ],
            [
              ["s00", "Control (unstressed)", "0", "0", "LTM", "n/a", "Fact", "High"],
              ["s01", "Cost shock", "0.1 (10%)", "0", "Held", "WC", "Interp", "Medium"],
            ],
          ),
        ],
      },
      {
        heading: "T2DS.4 Stressed flows and metrics",
        level: 4,
        line: 104,
        blocks: [
          table(
            106,
            ["Metric", "s00", "s01", "Source"],
            [
              ["All-in cover (x)", "3.10", "2.00", "Filing p.1"],
              ["Net leverage (x)", "1.25", "Not calculated: net debt is missing", "Filing p.1"],
            ],
          ),
        ],
      },
    ],
  };
}

const view = (entries: OutputEntry[]) =>
  ({ catalogue: undefined, lead: undefined, entries, modules: [], models: [] }) as ReportView;

function entryOf(module: string, sections: unknown[], established = true): OutputEntry {
  return {
    selected: true,
    output: {
      id: module,
      sha256: "e".repeat(64),
      module,
      label: "",
      href: "",
      state: { established, declared: null },
      charts:
        module === "CP-4"
          ? [
              {
                title: "Covenant headroom",
                table: 43,
                kind: "bullet",
                direction: 4,
                label: [0],
                threshold: 1,
                current: 2,
                headroom: 3,
                unit: "",
                columns: [1, 2],
              },
            ]
          : [],
    },
    sections,
  } as unknown as OutputEntry;
}
const bottom = (text: string) => ({
  heading: "Bottom line",
  level: 3,
  line: 18,
  blocks: [{ type: "text", line: 20, end: 20, text }],
});
const findings = { heading: "Findings", level: 2, line: 16, blocks: [] };

const liquidity = entryOf("CP-2D", [
  findings,
  bottom("Liquidity lasts to the horizon."),
  {
    heading: "T2E.5 Funding gap",
    level: 3,
    line: 40,
    blocks: [
      table(
        42,
        ["Line", "Value (USD millions)"],
        [
          ["Horizon", "2026-03-31"],
          ["Funding gap", "120.5"],
        ],
      ),
    ],
  },
]);
const legal = entryOf("CP-4", [
  findings,
  bottom("The covenants hold."),
  {
    heading: "Chart data: covenant headroom",
    level: 3,
    line: 41,
    blocks: [
      table(
        43,
        [
          "Test",
          "Threshold",
          "Current",
          "Headroom",
          "Direction",
          "Reporting unit",
          "Basis and limitation",
        ],
        [["Net leverage", "5.0", "4.2", "0.8x", "Passes at or below", "x", "Synthetic."]],
      ),
    ],
  },
]);
const forward = entryOf("CP-2G", [
  findings,
  bottom("The view."),
  {
    heading: "Limitations",
    level: 3,
    line: 30,
    blocks: [
      {
        type: "text",
        line: 32,
        end: 33,
        text: "- The break tests reuse watch levels, not covenant tests; covenant compliance belongs to the legal module.\n- Debt maturities and refinancing feasibility are not modelled; the maturity wall and funding gap belong to the liquidity and refinancing modules.",
      },
    ],
  },
]);

const schedule = {
  years: [
    { year: 2026, label: "FY2026", key: "FY2026", cell: { text: "500", value: 500, reason: null } },
    {
      year: 2028,
      label: "FY2028",
      key: "FY2028",
      cell: { text: "1,250", value: 1250, reason: null },
    },
  ],
  offAxis: [],
  unit: "US$m",
  reason: null,
};

function breaks(entries: OutputEntry[], cells = [value("212"), value("295"), value("397")]) {
  return render(
    <WhatBreaks
      view={view(entries)}
      folder="current"
      liquidity={readMeasure(model(cells), "accessible liquidity", /^Accessible liquidity\b/)}
      group="Base case"
      caseName="Base case"
      schedule={schedule}
      source={(name) => <button type="button">{`Show sources for ${name}`}</button>}
    />,
  );
}

it("states the liquidity module's funding gap as that module's figure, with horizon, unit and trace", () => {
  breaks([liquidity]);
  const part = within(screen.getByRole("region", { name: "Funding gap" }));
  expect(part.getByText("$121m")).toBeInTheDocument();
  // Named by the module and the row's own label, never the page's own wording.
  expect(part.getByText("Liquidity: Funding gap · 31 Mar 2026 · $m")).toBeInTheDocument();
  expect(part.queryByText(/horizon end/)).toBeNull();
  expect(part.getByRole("link", { name: "Source for Liquidity's Funding gap" })).toHaveAttribute(
    "href",
    expect.stringContaining("-45") as string,
  );
  expect(screen.queryByText(/No module states a shortfall/)).toBeNull();
});

it("names the modules it looked at when neither states a funding gap", () => {
  breaks([]);
  expect(
    within(screen.getByRole("region", { name: "Funding gap" })).getByText(
      "Liquidity did not run in this run. Refinancing & LME did not run in this run.",
    ),
  ).toBeInTheDocument();
});

it("shows the liquidity path and the maturity schedule apart as vertical column charts with a trace per figure", () => {
  breaks([forward]);
  const pathEl = screen.getByRole("region", { name: "Accessible liquidity, Base case" });
  const path = within(pathEl);
  const pathSvg = path.getByRole("img");
  expect(pathSvg.getAttribute("data-layout")).toBe("columns");
  const pathBars = [...pathSvg.querySelectorAll("rect[data-bar]")];
  expect(pathBars.map((bar) => bar.getAttribute("data-bar"))).toEqual([
    "FY2025E",
    "FY2026E",
    "FY2027E",
  ]);
  const pathXs = pathBars.map((bar) => Number(bar.getAttribute("x")));
  expect(pathXs[0]).toBeLessThan(pathXs[1] ?? 0);
  expect(pathXs[1]).toBeLessThan(pathXs[2] ?? 0);
  expect(Number(pathBars[2]?.getAttribute("height"))).toBeGreaterThan(
    Number(pathBars[0]?.getAttribute("height")),
  );
  for (const [year, figure] of [
    ["FY2025E", "212"],
    ["FY2026E", "295"],
    ["FY2027E", "397"],
  ] as const) {
    expect(path.getByText(year)).toBeInTheDocument();
    expect(pathEl.querySelector(`[data-period="${year}"] [data-part="value"]`)?.textContent).toBe(
      figure,
    );
    expect(
      path.getByRole("button", { name: `Show sources for Accessible liquidity, ${year}` }),
    ).toBeInTheDocument();
  }
  const debtEl = screen.getByRole("region", { name: "Debt maturing" });
  const debt = within(debtEl);
  const debtSvg = debt.getByRole("img");
  expect(debtSvg.getAttribute("data-layout")).toBe("columns");
  const debtBars = [...debtSvg.querySelectorAll("rect[data-bar]")];
  expect(debtBars.map((bar) => bar.getAttribute("data-bar"))).toEqual(["FY2026", "FY2028"]);
  expect(Number(debtBars[0]?.getAttribute("x"))).toBeLessThan(
    Number(debtBars[1]?.getAttribute("x")),
  );
  expect(debt.getByText("FY2028")).toBeInTheDocument();
  expect(debtEl.querySelector('[data-period="FY2028"] [data-part="value"]')?.textContent).toBe(
    "1,250",
  );
  expect(path.queryByText("1,250")).toBeNull();
  for (const text of [...pathSvg.querySelectorAll("text"), ...debtSvg.querySelectorAll("text")]) {
    expect(Number(text.getAttribute("font-size"))).toBeGreaterThanOrEqual(12);
  }
  // The page says what it does and links to the model's own limitations; it quotes no sentence.
  expect(
    screen.getByText(
      "This page shows the model's liquidity and the maturity schedule apart; it does not set one against the other.",
    ),
  ).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Forward credit model's limitations" })).toHaveAttribute(
    "href",
    "#modules/CP-2G",
  );
  expect(screen.queryByText(/refinancing feasibility/)).toBeNull();
});

it("shows each covenant test as the legal module writes it, with the model's caveat in words", () => {
  breaks([legal, forward]);
  const part = within(screen.getByRole("region", { name: "Covenant tests" }));
  expect(part.getByText("Net leverage")).toBeInTheDocument();
  // Each cell as written, the unit column once: the page joins no unit to a figure.
  expect(part.getByText("5.0")).toBeInTheDocument();
  expect(part.getByText("4.2")).toBeInTheDocument();
  expect(part.getByText("0.8x")).toBeInTheDocument();
  expect(part.queryByText("5.0 x")).toBeNull();
  expect(part.getAllByText("Unit x").length).toBeGreaterThan(0);
  expect(part.getByText("Passes at or below")).toBeInTheDocument();
  expect(
    part.getByText("This forecast's figures are not set against the covenant tests above."),
  ).toBeInTheDocument();
  expect(part.queryByText(/break tests reuse/)).toBeNull();
  expect(part.getByRole("link", { name: "Source for the Net leverage test" })).toBeInTheDocument();
});

it("draws a covenant test as its current figure against its level, on the test's own scale", () => {
  const { container } = breaks([legal, forward]);
  const test = screen
    .getByRole("region", { name: "Covenant tests" })
    .querySelector("li") as HTMLElement;
  expect(within(test).getByText("Net leverage")).toBeInTheDocument();
  // 4.2 against 5.0 on a scale of 5.0 x 1.15: position only, no figure of its own.
  const bar = test.querySelector("[data-limit-bar]") as HTMLElement;
  expect(bar).toHaveAttribute("aria-hidden", "true");
  expect(bar).toHaveTextContent("");
  expect(bar.querySelector("[data-current]")).toHaveAttribute("data-current", "73%");
  expect(bar.querySelector("[data-level]")).toHaveAttribute("data-level", "87%");
  // A test whose current figure is not given draws its level alone, never a bar at zero.
  for (const drawn of container.querySelectorAll("[data-limit-bar]"))
    expect(drawn.querySelector("[data-level]")).not.toBeNull();
});

it("draws the covenant current figure as a mark, with no blue fill from zero (ruling R1)", () => {
  breaks([legal, forward]);
  const bar = screen
    .getByRole("region", { name: "Covenant tests" })
    .querySelector("[data-limit-bar]") as HTMLElement;
  const current = bar.querySelector("[data-current]") as HTMLElement;
  expect(bar.querySelector(".bg-chart-1")).toBeNull();
  expect(current.style.width).toBe("");
  expect(current.style.left).toBe("73%");
  expect(bar.querySelector("[data-level]")).not.toBeNull();
});

it("draws the legal module blocked in the designed blocked state with its reason", () => {
  const blockedLegal = entryOf("CP-4", [
    findings,
    bottom("Not assessable: no executed governing document available."),
  ]);
  breaks([blockedLegal]);
  const part = within(screen.getByRole("region", { name: "Covenant tests" }));
  expect(part.getByText("Not assessable")).toBeInTheDocument();
  expect(part.getByText(/no executed governing document available/)).toBeInTheDocument();
});

it("draws the stress scenarios as one small multiple with each cell's figure and gaps in words", () => {
  breaks([downside()]);
  const stress = within(screen.getByRole("group", { name: "Point-in-time stress" }));
  const reading = stress.getByRole("img").getAttribute("aria-label") ?? "";
  expect(reading).toContain("Control (unstressed): All-in cover (x) 3.10");
  expect(reading).toContain("Cost shock: All-in cover (x) 2.00, Net leverage (x) not calculated");
  expect(stress.queryByText(/net debt is missing/)).toBeNull();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Point-in-time stress" })).getByRole("button", {
      name: /^Sources/iu,
    }),
  );
  expect(
    within(screen.getByRole("dialog")).getByText(
      /Cost shock, Net leverage \(x\): net debt is missing/,
    ),
  ).toBeVisible();
});

it("names why a part cannot be drawn: no downside module, no liquidity for the case", () => {
  breaks([], []);
  expect(screen.getByText("Downside did not run in this run.")).toBeInTheDocument();
  expect(
    screen.getByText("The model publishes no accessible liquidity figure."),
  ).toBeInTheDocument();
});

it("draws every scenario name whole, wrapped onto more lines where the column is narrow", () => {
  const long = "Cost, cash-interest and refinancing shock combined";
  const entry = downside();
  const scenarios = entry.sections.find(({ heading }) => heading === "T2DS.1 Scenarios");
  const block = scenarios?.blocks[0];
  if (block?.type !== "table") throw new Error("fixture");
  const second = block.rows[1];
  if (second) second.cells[1] = long;
  breaks([entry]);
  const drawing = within(screen.getByRole("group", { name: "Point-in-time stress" })).getByRole(
    "img",
  );
  const names = [...drawing.querySelectorAll("text")]
    .filter((text) => text.querySelector("tspan"))
    .map((text) => [...text.querySelectorAll("tspan")].map((line) => line.textContent));
  const drawn = names.find((lines) => lines[0]?.startsWith("Cost,"));
  expect(drawn?.length).toBeGreaterThan(1);
  expect(drawn?.join(" ")).toBe(long);
  expect(drawing.textContent).not.toContain("…");
});

it("draws a figure below zero on its own side of zero and tells zero apart from a small figure", () => {
  const entry = downside();
  const flows = entry.sections.find(
    ({ heading }) => heading === "T2DS.4 Stressed flows and metrics",
  );
  const block = flows?.blocks[0];
  if (block?.type !== "table") throw new Error("fixture");
  block.rows.unshift({
    line: 105,
    cells: ["Stressed FCF (US$m)", "0.00", "-5.1250", "Filing p.1"],
  });
  const cover = block.rows.find(({ cells }) => cells[0] === "All-in cover (x)");
  if (cover) cover.cells = ["All-in cover (x)", "0.04", "0.00", "Filing p.1"];
  breaks([entry]);
  const drawing = within(screen.getByRole("group", { name: "Point-in-time stress" })).getByRole(
    "img",
  );
  // A figure below zero is drawn left of the zero line in its row's own colour, its sign as
  // written: no signal colour stands without a word.
  expect(within(drawing).getByText("-5.1250")).toBeInTheDocument();
  expect(drawing.querySelector(".fill-chart-4")).toBeNull();
  // Zero is a tick on the zero line; a figure above zero is a bar of its own, however small.
  expect(drawing.querySelectorAll("[data-zero]").length).toBe(2);
  const small = drawing.querySelector('[data-bar="All-in cover (x) 0.04"]');
  expect(Number(small?.getAttribute("width"))).toBeGreaterThanOrEqual(3);
});

it("draws a funding-gap figure as written with the unit it states, and the row's notes", () => {
  const liquidity = entryOf("CP-2D", [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "T2E.5 Funding gap",
      level: 4,
      line: 40,
      blocks: [
        table(
          42,
          ["Line", "Value", "Notes", "Source"],
          [["Funding gap", "USD 120m", "uses RCF", "T2E.5.r01"]],
        ),
      ],
    },
  ]);
  breaks([liquidity]);
  const part = within(screen.getByRole("region", { name: "Funding gap" }));
  // As written: not the gap chip, and no "unit not stated" beside a figure that states its unit.
  expect(part.getByText("USD 120m")).not.toHaveClass("border-dashed");
  expect(part.getByText("USD 120m").closest(".gap-hatch")).toBeNull();
  expect(part.queryByText(/unit not stated/)).toBeNull();
  expect(part.getByText(/horizon not stated/)).toBeInTheDocument();
  expect(part.getByText("uses RCF")).toBeInTheDocument();
  expect(part.queryByText(/T2E\.5/)).toBeNull();
});

it("opens each stress measure's own matrix row from its trace", () => {
  breaks([downside()]);
  const stress = within(screen.getByRole("group", { name: "Point-in-time stress" }));
  const cover = stress
    .getByRole("link", { name: "Source for stress, All-in cover (x)" })
    .getAttribute("href");
  const leverage = stress
    .getByRole("link", { name: "Source for stress, Net leverage (x)" })
    .getAttribute("href");
  // The table's rows sit at lines 108 and 109: each measure opens its own.
  expect(cover).toMatch(/108$/u);
  expect(leverage).toMatch(/109$/u);
});

it("names the table, not a row, where the matrix records no row line", () => {
  const entry = downside();
  const flows = entry.sections.find(
    ({ heading }) => heading === "T2DS.4 Stressed flows and metrics",
  );
  const block = flows?.blocks[0];
  if (block?.type !== "table") throw new Error("fixture");
  for (const row of block.rows) delete (row as { line?: number }).line;
  breaks([entry]);
  const stress = within(screen.getByRole("group", { name: "Point-in-time stress" }));
  expect(
    stress.getByRole("link", { name: "Source table for stress, All-in cover (x)" }),
  ).toHaveAttribute("href", expect.stringMatching(/106$/u) as string);
});

it("labels a figure with its leading multiple and keeps the module's qualification as a note", () => {
  const QUALIFIED = "4.88x; separate 2024-10-18 dividend-only pro forma 6.02x";
  const entry = downside();
  const metrics = entry.sections.find(
    (item) => item.heading === "T2DS.4 Stressed flows and metrics",
  );
  const block = metrics?.blocks[0];
  if (block?.type !== "table") throw new Error("metrics table missing");
  block.rows = [{ line: 108, cells: ["Net leverage", QUALIFIED, "6.10x", "Filing p.1"] }];
  render(
    <WhatBreaks
      view={view([entry])}
      folder="current"
      liquidity={readMeasure(
        model([value("212"), value("295"), value("397")]),
        "accessible liquidity",
        /^Accessible liquidity\b/,
      )}
      group="Base case"
      caseName="Base case"
      schedule={schedule}
      source={(name) => <button type="button">{`Show sources for ${name}`}</button>}
    />,
  );
  const stress = within(screen.getByRole("group", { name: "Point-in-time stress" }));
  const labels = [...stress.getByRole("img").querySelectorAll("text")].map(
    (item) => item.textContent,
  );
  expect(labels).toContain("4.88x");
  expect(labels).not.toContain(QUALIFIED);
  expect(stress.getByRole("img").querySelector('[data-pro-forma="6.02x"]')).not.toBeNull();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Point-in-time stress" })).getByRole("button", {
      name: /^Sources/iu,
    }),
  );
  expect(
    within(screen.getByRole("dialog")).getByText(new RegExp(`Net leverage: ${QUALIFIED}`)),
  ).toBeVisible();
});

function fundingStats(entry: OutputEntry) {
  const empty = { measure: null, rows: [], what: "" };
  const selection = { group: "Base case", caseName: "Base case", basis: "", folder: "current" };
  render(<ForecastStats {...selection} view={view([entry])} leverage={empty} cover={empty} />);
  return within(screen.getByLabelText("Forecast figures"));
}

it.each<[string, string | string[], string, string, string?]>([
  ["Funding gap subject to draw limits", "Amount (USD millions)", "120 to 150", " · $m"],
  ["CP-2D Funding gap subject to draw limits", "Amount (USD millions)", "120 to 150", " · $m"],
  ["CP-2D Funding gap", "Amount (USD millions)", "120 to 150", " · $m"],
  ["Funding gap", "Amount (USD millions)", "120 to 150 (subject to the draw cap)", " · $m"],
  ["Funding gap", "Amount (USD millions)", "Up to 150", " · $m"],
  ["Funding gap", "Amount (USD millions)", "$120m", ""],
  ["Funding gap", "Amount (USD millions)", "USD 120 million", ""],
  ["Funding gap", "Amount (USD millions)", "120m", " · $m"],
  ["Funding gap", "Amount (USD millions)", "1.2bn", " · USD"],
  ["Funding gap", "Amount (USD millions)", "$120", " · $m"],
  ["Funding gap", "Amount (EUR millions)", "120 to 150m", " · €m"],
  ["Funding gap", "Value (USD millions)", "2 x 60", " · $m"],
  ["Funding gap", ["Amount", "Unit"], "120m", " · £m", "GBP millions"],
  ["Funding gap", "Amount (after revolver draw)", "120m", ""],
  ["Funding gap", "Amount (EUR millions)", "€50m", ""],
  ["Funding gap", "Amount (%)", "120%", ""],
  ["Funding gap", "Amount (x)", "2.5x", ""],
])("shows reporting unit only when %s (%j: %s) lacks one", (row, header, text, unit, unitCol) => {
  const hdr = ["Line", ...(Array.isArray(header) ? header : [header])];
  const r0 = ["Horizon", "2026-03-31", ...(unitCol ? [""] : [])];
  const r1 = [row, text, ...(unitCol ? [unitCol] : [])];
  const stats = fundingStats(
    entryOf("CP-2D", [{ ...bottom(""), blocks: [table(42, hdr, [r0, r1])] }]),
  );
  const q = header.includes("revolver")
    ? "after revolver draw"
    : row.replace(/^(?:CP-2D\s+)?(?:Funding gap$)?/, "");
  expect(stats.getByText(text)).toBeVisible();
  expect(stats.getByText(`Liquidity${q ? ` · ${q}` : ""} · 31 Mar 2026${unit}`)).toBeVisible();
  expect(stats.queryByText(/CP-2D/)).toBeNull();
});

// Verbatim rows of the replayed TDG refinancing handoff's "Funding gap" table: the Horizon row states a
// dash under Amount and its one year under Years; the Funding gap row states 0 under Amount.
it("draws the refinancing module's stated zero as 0 and no bare dash as its horizon", () => {
  const refinancing = entryOf("CP-3C", [
    findings,
    bottom("Refinancing is covered."),
    {
      heading: "Funding gap",
      level: 3,
      line: 92,
      blocks: [
        table(
          94,
          ["Line", "Amount", "Drawn", "Years", "Committed", "Currency", "Scale"],
          [
            ["Horizon", "—", "—", "1", "—", "USD", "million"],
            ["Available liquidity", "7104", "—", "1", "—", "USD", "million"],
            ["Funding gap", "0", "—", "1", "—", "USD", "million"],
          ],
        ),
      ],
    },
  ]);
  breaks([refinancing]);
  const part = within(screen.getByRole("region", { name: "Funding gap" }));
  // The horizon is the one year the Horizon row states under Years, not the dash under Amount.
  expect(part.getByText("Refinancing & LME: Funding gap · Years: 1 · $m")).toBeInTheDocument();
  expect(part.queryByText(/ · — · /)).toBeNull();
  const amount = part.getByText("Amount").closest("div");
  expect(amount).toHaveTextContent("Amount$0m");
  expect(fundingStats(refinancing).getByText("Refinancing & LME · 1-year horizon")).toBeVisible();
});

it("draws negative liquidity downward from y(0), zero at height 0, gap slots, offAxis after a break, and scrolls wide series", () => {
  const labels = Array.from({ length: 12 }, (_, at) => `FY${String(2025 + at)}E`);
  const cells = [
    value("-50"),
    value("0"),
    { status: "na", display: "n.a.", reason: "Not modelled" },
    ...labels.slice(3).map((_, at) => value(String((at + 1) * 40))),
  ];
  const offAxisSchedule = {
    years: [
      {
        year: 2028,
        label: "FY2028",
        key: "FY2028",
        cell: { text: "1,250", value: 1250, reason: null },
      },
      {
        year: 2026,
        label: "FY2026",
        key: "FY2026",
        cell: { text: "500", value: 500, reason: null },
      },
    ],
    offAxis: [
      {
        year: 0,
        label: "Thereafter",
        key: "Thereafter",
        cell: { text: "2,400", value: 2400, reason: null },
      },
    ],
    unit: "US$m",
    reason: null,
  };
  render(
    <WhatBreaks
      view={view([forward])}
      folder="current"
      liquidity={readMeasure(
        model(cells, labels),
        "accessible liquidity",
        /^Accessible liquidity\b/,
      )}
      group="Base case"
      caseName="Base case"
      schedule={offAxisSchedule}
      source={(name) => <button type="button">{`Show sources for ${name}`}</button>}
    />,
  );
  const pathEl = screen.getByRole("region", { name: "Accessible liquidity, Base case" });
  const scroller = within(pathEl).getByRole("region", {
    name: "Accessible liquidity figure, scrolls sideways",
  });
  expect(scroller).toHaveAttribute("tabindex", "0");
  const pathSvg = within(pathEl).getByRole("img");
  expect(Number(pathSvg.getAttribute("width"))).toBeGreaterThan(600);
  const negBar = pathSvg.querySelector('rect[data-bar="FY2025E"]');
  const zeroBar = pathSvg.querySelector('rect[data-bar="FY2026E"]');
  const posBar = pathSvg.querySelector('rect[data-bar="FY2028E"]');
  const negY = Number(negBar?.getAttribute("y"));
  const negH = Number(negBar?.getAttribute("height"));
  const zeroY = Number(zeroBar?.getAttribute("y"));
  expect(negY).toBeCloseTo(zeroY, 6);
  expect(negH).toBeGreaterThan(0);
  expect(Number(zeroBar?.getAttribute("height"))).toBe(0);
  expect(pathSvg.querySelector('[data-zero="FY2026E"]')).not.toBeNull();
  const negLabelY = Number(
    pathSvg.querySelector('[data-period="FY2025E"] [data-part="value"]')?.getAttribute("y"),
  );
  expect(negLabelY).toBeGreaterThan(negY + negH);
  expect(Number(posBar?.getAttribute("y")) + Number(posBar?.getAttribute("height"))).toBeCloseTo(
    zeroY,
    6,
  );
  expect(pathSvg.querySelector('[data-gap="n.a.: Not modelled"]')).not.toBeNull();

  const debtEl = screen.getByRole("region", { name: "Debt maturing" });
  const debtSvg = within(debtEl).getByRole("img");
  expect(debtSvg.querySelector("[data-axis-break]")).not.toBeNull();
  const debtBars = [...debtSvg.querySelectorAll("rect[data-bar]")];
  expect(debtBars.map((bar) => bar.getAttribute("data-bar"))).toEqual([
    "FY2026",
    "FY2028",
    "Thereafter",
  ]);
  expect(debtBars[2]).toHaveAttribute("data-off-axis");
  const debtXs = debtBars.map((bar) => Number(bar.getAttribute("x")));
  expect(debtXs[0]).toBeLessThan(debtXs[1] ?? 0);
  expect(debtXs[1]).toBeLessThan(debtXs[2] ?? 0);
});

it("preserves No value stated on blank maturity cells and avoids an inverted break line when zero sits at plotTop", () => {
  const mixedSchedule = {
    years: [
      {
        year: 2026,
        label: "FY2026",
        key: "FY2026",
        cell: { text: "", value: null, reason: "No value stated" },
      },
      {
        year: 2027,
        label: "FY2027",
        key: "FY2027",
        cell: { text: "-500", value: -500, reason: null },
      },
    ],
    offAxis: [
      {
        year: 0,
        label: "Thereafter",
        key: "Thereafter",
        cell: { text: "-200", value: -200, reason: null },
      },
    ],
    unit: "US$m",
    reason: null,
  };
  render(
    <WhatBreaks
      view={view([forward])}
      folder="current"
      liquidity={readMeasure(
        model([value("212"), value("295"), value("397")]),
        "accessible liquidity",
        /^Accessible liquidity\b/,
      )}
      group="Base case"
      caseName="Base case"
      schedule={mixedSchedule}
      source={(name) => <button type="button">{`Show sources for ${name}`}</button>}
    />,
  );
  const debtEl = screen.getByRole("region", { name: "Debt maturing" });
  expect(debtEl.querySelector('[data-gap="No value stated"]')).not.toBeNull();
  const debtSvg = within(debtEl).getByRole("img");
  for (const line of debtSvg.querySelectorAll("line[stroke-dasharray]")) {
    expect(Number(line.getAttribute("y2"))).toBeGreaterThanOrEqual(Number(line.getAttribute("y1")));
  }
});

it("draws a stated threshold on its own measure's scale and traces its exact break row", () => {
  const entry = downside();
  entry.sections.push({
    heading: "T2B.6 Break-point register",
    level: 4,
    line: 130,
    blocks: [
      table(
        132,
        ["Test", "Level", "Required EBITDA decline"],
        [
          ["All-in cover watch", "2.5x", "12.4%"],
          ["Interest coverage watch", "1.0x", "38.7%"],
          ["Net leverage watch level", "", "32%"],
        ],
      ),
    ],
  });
  breaks([entry]);
  const panel = within(screen.getByRole("group", { name: "Point-in-time stress" }));
  const drawing = panel.getByRole("img");
  const lines = [...drawing.querySelectorAll("[data-reference]")];
  expect(lines.map((line) => line.getAttribute("data-reference-value"))).toEqual(["2.5"]);
  expect(lines[0]).toHaveAttribute("stroke-dasharray", "3 3");
  expect(drawing).toHaveAccessibleName(/\+0\.60x over 2\.50x watch/);
  expect(drawing).toHaveAccessibleName(/−0\.50x below 2\.50x watch/);
  expect(panel.getByRole("link", { name: "Source for All-in cover watch" })).toHaveAttribute(
    "href",
    expect.stringMatching(/134$/u) as string,
  );
  expect(panel.queryByText(/38\.7%|32%/)).toBeNull();
});

it("draws every maturity amount and label without a sideways scroll in a narrow column", () => {
  // The six rows the 2026-12-01 browser check saw cut off ('12637' read '1263'), in the 267px
  // column it measured at 1024px: six columns do not fit it. Expected texts are written by hand.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ width: 267 } as DOMRect);
  const item = (label: string, text: string, number: number) => ({
    year: Number(label.slice(2)) || 0,
    label,
    key: label,
    cell: { text, value: number, reason: null },
  });
  const rows = [
    ["FY2025", "93", 93],
    ["FY2026", "92", 92],
    ["FY2027", "92", 92],
    ["FY2028", "6637", 6637],
    ["FY2029", "4768", 4768],
    ["Thereafter (FY2030 onward)", "12637", 12637],
  ] as const;
  render(
    <WhatBreaks
      view={view([])}
      folder="current"
      liquidity={readMeasure(model([]), "accessible liquidity", /^Accessible liquidity\b/)}
      group="Base case"
      caseName="Base case"
      schedule={{
        years: rows.slice(0, 5).map(([label, text, number]) => item(label, text, number)),
        offAxis: rows.slice(5).map(([label, text, number]) => item(label, text, number)),
        unit: "US$m",
        reason: null,
      }}
    />,
  );
  const part = screen.getByRole("region", { name: "Debt maturing" });
  expect(within(part).queryByRole("region", { name: /scrolls sideways/ })).toBeNull();
  for (const svg of part.querySelectorAll("svg[width]"))
    expect(Number(svg.getAttribute("width")) || 0).toBeLessThanOrEqual(267);
  const drawn = [...part.querySelectorAll("[data-period]")].map((row) => [
    row.querySelector('[data-part="label"]')?.textContent,
    row.querySelector('[data-part="value"]')?.textContent,
  ]);
  expect(drawn).toEqual(rows.map(([label, text]) => [label, text]));
  const widthOf = (label: string) =>
    parseFloat(part.querySelector<HTMLElement>(`[data-bar="${label}"]`)?.style.width ?? "");
  expect(widthOf("Thereafter (FY2030 onward)")).toBe(100);
  expect(widthOf("FY2028")).toBeCloseTo((6637 / 12637) * 100, 1);
});

it("resolves CP-1 Accessible liquidity cleanly without mutating model cells or mixing incompatible periods/units", () => {
  const naReason =
    "Financial foundation prints revolver availability of USD 996m only in coverage data and chart data tables, not under a period column";
  const naCell = { status: "na", exact: null, display: "n.a.", reason: naReason };
  const alsnModel = {
    cashflow: {
      units: "USD millions",
      columns: [
        { label: "FY2027E", group: "Base case" },
        { label: "FY2028E", group: "Base case" },
        { label: "FY2029E", group: "Base case" },
      ],
      rows: [
        {
          label: "Closing cash",
          band: "Cash and liquidity",
          kind: "money",
          total: false,
          cells: [value("1050.66737308"), value("1624.7362616216"), value("2219.614695934032")],
        },
        {
          label: LIQUIDITY,
          band: "Cash and liquidity",
          kind: "money",
          total: false,
          cells: [naCell, naCell, naCell],
        },
      ],
    },
  };
  const cp1CrossPeriodAndScale: OutputEntry = {
    selected: true,
    output: {
      id: "cp1",
      sha256: "d".repeat(64),
      module: "CP-1",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Field", "Period", "Value", "Unit", "Basis"],
            [
              ["undrawn committed facilities", "9M 2026", "996", "USD (millions)", "Revolver"],
              // Stale period FY2024 in Coverage data must NEVER be summed with 9M 2026 undrawn!
              ["cash", "FY2024", "781", "USD (millions)", "Old filing"],
            ],
          ),
        ],
      },
      {
        heading: "Chart data: liquidity",
        level: 3,
        line: 40,
        blocks: [
          table(
            42,
            ["Period", "Cash", "Undrawn committed facilities", "Reporting unit", "Basis"],
            [["2026-09-30", "497", "996", "US$m", "Revolver availability"]],
          ),
        ],
      },
    ],
  };

  // CP-1 with only Cash and Undrawn (no explicit Accessible liquidity row) must NOT sum Cash + Undrawn.
  expect(cp1LiquidityFallback([cp1CrossPeriodAndScale])).toBeNull();

  // Parenthesized thousands must NOT be treated as millions (1000x bug check).
  const mixedScaleCp1: OutputEntry = {
    ...cp1CrossPeriodAndScale,
    sections: [
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Field", "Period", "Value", "Unit"],
            [
              ["undrawn committed facilities", "9M 2026", "996", "USD millions"],
              ["cash", "9M 2026", "497000", "USD (thousands)"],
            ],
          ),
        ],
      },
    ],
  };
  expect(unitsCompatible("USD millions", "USD (thousands)")).toBe(false);
  expect(cp1LiquidityFallback([mixedScaleCp1])).toBeNull();

  // Direct WhatBreaks with Cash+Undrawn-only CP-1 preserves model n.a. gaps and fabricates no $1,493m sum.
  const { unmount: unmountCashOnly } = render(
    <WhatBreaks
      view={view([cp1CrossPeriodAndScale])}
      folder="current"
      liquidity={readMeasure(alsnModel, "accessible liquidity", /^Accessible liquidity\b/)}
      group="Base case"
      caseName="Base case"
      schedule={schedule}
    />,
  );
  const unresolvedPath = screen.getByRole("region", { name: "Accessible liquidity, Base case" });
  expect(within(unresolvedPath).getAllByText(/n\.a\./)).toHaveLength(3);
  expect(within(unresolvedPath).queryByText(/\$1,493m/)).toBeNull();
  unmountCashOnly();

  // Explicit numeric CP-1 Accessible liquidity renders strictly as a historical reference alongside forecast gaps.
  const cp1Explicit: OutputEntry = {
    ...cp1CrossPeriodAndScale,
    sections: [
      {
        heading: "Chart data: liquidity",
        level: 3,
        line: 40,
        blocks: [
          table(
            42,
            [
              "Period",
              "Cash",
              "Undrawn committed facilities",
              "Accessible liquidity",
              "Reporting unit",
              "Basis",
            ],
            [["2026-09-30", "497", "996", "1493", "US$m", "Revolver availability"]],
          ),
        ],
      },
    ],
  };
  expect(cp1LiquidityFallback([cp1Explicit])).toMatchObject({
    period: "2026-09-30",
    line: 44,
    accessible: "1493",
  });
  const { unmount } = render(
    <WhatBreaks
      view={view([cp1Explicit])}
      folder="current"
      liquidity={readMeasure(alsnModel, "accessible liquidity", /^Accessible liquidity\b/)}
      group="Base case"
      caseName="Base case"
      schedule={schedule}
    />,
  );
  const fallbackPath = screen.getByRole("region", { name: "Accessible liquidity, Base case" });
  expect(within(fallbackPath).queryByRole("img")).toBeNull();
  expect(within(fallbackPath).getAllByText(/n\.a\./)).toHaveLength(3);
  expect(
    within(fallbackPath).getByText(
      /Latest stated historical accessible liquidity \(Financial foundation · Sep-26\):/,
    ),
  ).toBeInTheDocument();
  expect(within(fallbackPath).getByText("$1,493m")).toBeInTheDocument();
  expect(
    within(fallbackPath).getByRole("link", {
      name: "Source for Financial foundation accessible liquidity, Sep-26",
    }),
  ).toHaveAttribute("href", expect.stringContaining("-44"));
  unmount();

  // Written CP-2G T2H.5 distinguishes Downside case vs Downside (CP-2G drivers) and traces to CP-2G T2H.5!
  const cp2gWritten: OutputEntry = {
    selected: true,
    output: {
      id: "cp2g",
      sha256: "e".repeat(64),
      module: "CP-2G",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "T2H.5 Liquidity roll-forward",
        level: 3,
        line: 70,
        blocks: [
          table(
            72,
            ["Period", "Case", "Accessible liquidity (USD millions)"],
            [
              ["FY2027E", "Downside case", "900"],
              ["FY2027E", "Downside (CP-2G drivers)", "1200"],
            ],
          ),
        ],
      },
    ],
  };
  // Empty modelUnits must NEVER bypass currency/scale compatibility against CP-2G T2H.5 headers.
  expect(writtenLiquidityFromForward([cp2gWritten], "").size).toBe(0);
  render(
    <WhatBreaks
      view={view([cp2gWritten])}
      folder="current"
      liquidity={readMeasure(alsnModel, "accessible liquidity", /^Accessible liquidity\b/)}
      group="Downside (CP-2G drivers)"
      caseName="Downside (CP-2G drivers)"
      units="USD millions"
      schedule={schedule}
    />,
  );
  const t2h5Path = screen.getByRole("region", {
    name: "Accessible liquidity, Downside (CP-2G drivers)",
  });
  expect(within(t2h5Path).getByText("$1,200m")).toBeInTheDocument();
  expect(within(t2h5Path).queryByText("$900m")).toBeNull();
  expect(
    within(t2h5Path).getByRole("link", {
      name: "Source for Forward credit model accessible liquidity, FY27E",
    }),
  ).toHaveAttribute("href", expect.stringContaining("-75"));
});

it("fails closed when the designated selected CP-2G entry is blocked or has parseError and trims padded header units", () => {
  const mkCp2g = (
    overrides: Partial<OutputEntry> & {
      parseError?: string;
      established?: boolean;
      header?: string;
    },
  ): OutputEntry => ({
    selected: overrides.selected ?? false,
    output: {
      id: overrides.output?.id ?? "cp2g-entry",
      sha256: "f".repeat(64),
      module: "CP-2G",
      label: "",
      href: "",
      ...(overrides.parseError ? { parseError: overrides.parseError } : {}),
      state: { established: overrides.established ?? true, declared: null },
    },
    sections: [
      {
        heading: "T2H.5 Liquidity roll-forward",
        level: 3,
        line: 70,
        blocks: [
          table(
            72,
            ["Period", "Case", overrides.header ?? "Accessible liquidity (USD millions)"],
            [["FY2027E", "Base case", "1250"]],
          ),
        ],
      },
    ],
  });

  const cleanDraft = mkCp2g({ selected: false });
  const parseErroredSelected = mkCp2g({ selected: true, parseError: "Corrupt markdown" });
  const blockedSelected = mkCp2g({ selected: true, established: false });

  expect(writtenLiquidityFromForward([parseErroredSelected, cleanDraft], "USD millions").size).toBe(
    0,
  );
  expect(writtenLiquidityFromForward([blockedSelected, cleanDraft], "USD millions").size).toBe(0);

  const paddedHeaderEntry = mkCp2g({
    selected: true,
    header: "Accessible liquidity ( USD millions )",
  });
  const liquidity = writtenLiquidityFromForward([paddedHeaderEntry], "USD millions");
  expect(liquidity.get("FY2027E\0base")?.unit).toBe("USD millions");
});

it("never fabricates Cash + Undrawn as Accessible liquidity and keeps CP-1 historical liquidity strictly as a labelled reference without hiding forecast gaps", () => {
  const cashAndUndrawnOnly: OutputEntry = {
    selected: true,
    output: {
      id: "cp1-cash-undrawn",
      sha256: "1".repeat(64),
      module: "CP-1",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Field", "Period", "Value", "Unit"],
            [
              ["cash", "9M 2026", "497", "US$m"],
              ["undrawn committed facilities", "9M 2026", "996", "US$m"],
            ],
          ),
        ],
      },
      {
        heading: "Chart data: liquidity",
        level: 3,
        line: 40,
        blocks: [
          table(
            42,
            ["Period", "Cash", "Undrawn committed facilities", "Reporting unit"],
            [["2026-09-30", "497", "996", "US$m"]],
          ),
        ],
      },
    ],
  };
  expect(cp1LiquidityFallback([cashAndUndrawnOnly])).toBeNull();

  const explicitGapWithComponents: OutputEntry = {
    selected: true,
    output: {
      id: "cp1-explicit-gap",
      sha256: "2".repeat(64),
      module: "CP-1",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Field", "Period", "Value", "Unit"],
            [
              ["accessible liquidity", "9M 2026", "Not supplied", "US$m"],
              ["cash", "9M 2026", "497", "US$m"],
              ["undrawn committed facilities", "9M 2026", "996", "US$m"],
            ],
          ),
        ],
      },
    ],
  };
  expect(cp1LiquidityFallback([explicitGapWithComponents])).toBeNull();

  const explicitStatedCp1: OutputEntry = {
    selected: true,
    output: {
      id: "cp1-explicit-stated",
      sha256: "3".repeat(64),
      module: "CP-1",
      label: "",
      href: "",
      state: { established: true, declared: null },
    },
    sections: [
      {
        heading: "Coverage data",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Field", "Period", "Value", "Unit"],
            [["accessible liquidity", "9M 2026", "1493", "US$m"]],
          ),
        ],
      },
    ],
  };
  const downsideGapReason = "Not calculated: minimum cash not disclosed";
  const downsideGapModel = {
    cashflow: {
      units: "USD millions",
      columns: [
        { label: "FY2027E", group: "Downside case" },
        { label: "FY2028E", group: "Downside case" },
      ],
      rows: [
        {
          label: LIQUIDITY,
          band: "Cash and liquidity",
          kind: "money",
          total: false,
          cells: [
            { status: "na", exact: null, display: "n.a.", reason: downsideGapReason },
            { status: "na", exact: null, display: "n.a.", reason: downsideGapReason },
          ],
        },
      ],
    },
  };

  const { unmount } = render(
    <WhatBreaks
      view={view([explicitStatedCp1])}
      folder="current"
      liquidity={readMeasure(downsideGapModel, "accessible liquidity", /^Accessible liquidity\b/)}
      group="Downside case"
      caseName="Downside case"
      units="USD millions"
      schedule={schedule}
    />,
  );
  const region = within(
    screen.getByRole("region", { name: "Accessible liquidity, Downside case" }),
  );
  expect(region.queryByRole("img")).toBeNull();
  expect(region.getAllByText(`n.a.: ${downsideGapReason}`)).toHaveLength(2);
  expect(
    region.getByText(
      /Latest stated historical accessible liquidity \(Financial foundation · 9M-26\):/,
    ),
  ).toBeInTheDocument();
  expect(region.getByText("$1,493m")).toBeInTheDocument();
  expect(
    region.getByRole("link", {
      name: "Source for Financial foundation accessible liquidity, 9M-26",
    }),
  ).toHaveAttribute("href", expect.stringContaining("-24"));
  unmount();
});
