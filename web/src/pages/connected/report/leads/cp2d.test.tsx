import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import { entry, table } from "../overview/rows.fixture";
import type { buildReportView } from "../../reportView";
import { Modules } from "../Modules";
import { bottomLine, EVENT_HEADERS, tableSection } from "./lead.fixture";
import { sectionsOf } from "./markdown.fixture";

afterEach(cleanup);

const SLOT_NAMES = [
  "Liquidity bridge",
  "Cash runway",
  "Funding dates",
  "Liquidity view",
  "Findings",
  "Statements and records",
];

function liquidityPage(entry: OutputEntry, asOf = "2025-03-31") {
  const view: ReturnType<typeof buildReportView> = {
    entries: [entry],
    modules: [{ id: "CP-2D", name: "Liquidity", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  };
  return (
    <Modules
      view={view}
      run={{ folder: "run", issuer: "Issuer", asOf } as PublishedRun}
      snapshot={{ chips: {} } as Snapshot}
    />
  );
}

function expectOrder() {
  const labels = screen
    .getAllByRole("region")
    .map((node) => node.getAttribute("aria-label"))
    .filter((label) => label !== null && SLOT_NAMES.includes(label));
  expect(labels).toEqual(SLOT_NAMES);
}

const STEPS = ["Step", "Amount", "Reporting unit", "Basis and limitation"];

// Independent bridge figures from the synthetic proof handoff.
function liquidity(rows: string[][], extra: OutputEntry["sections"] = []) {
  const made = entry(
    "CP-2D",
    [
      {
        title: "Liquidity bridge",
        table: 22,
        unit: "US$m",
        columns: [1],
        kind: "waterfall",
        amount: 1,
      },
    ],
    [tableSection("Chart data: liquidity bridge", table(22, STEPS, rows)), ...extra],
  );
  made.output.events = [{ lane: "Financing", table: 31, gap: null }];
  return made;
}

const BRIDGE = [
  ["Opening accessible liquidity", "900", "US$m", "Synthetic."],
  ["Free cash flow", "120", "US$m", "Synthetic."],
  ["Debt repayment", "-450", "US$m", "Synthetic."],
  ["Closing accessible liquidity", "570", "US$m", "Synthetic."],
];

const EVENTS = tableSection(
  "Events: Financing",
  table(31, EVENT_HEADERS, [
    [
      "2026",
      "year",
      "2024-11-07",
      "Synthetic maturity",
      "Scheduled — maturity",
      "Filing p.2",
      "Wall",
    ],
    [
      "2025-03-31",
      "day",
      "2024-11-07",
      "Synthetic note",
      "Scheduled — matures",
      "Filing p.1",
      "Wall",
    ],
  ]),
);

it("draws the bridge from opening to closing with each step as written, and its table", () => {
  render(liquidityPage(liquidity(BRIDGE, [EVENTS])));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  const figure = within(tile).getByRole("img");
  expect(figure).toHaveAccessibleName(/900.*570/);
  // F14: each figure as the module wrote it; no "+" it did not write.
  for (const text of ["900", "120", "-450", "570"])
    expect(within(figure).getByText(text)).toBeInTheDocument();
  expect(within(figure).queryByText("+120")).toBeNull();
  expect(within(tile).getByText("$m")).toBeVisible();
  for (const word of ["Opening and closing", "Adds", "Uses"])
    expect(within(tile).getByText(word)).toBeVisible();
  expect(within(tile).getByRole("heading")).toHaveTextContent(/^Liquidity bridge$/);
  // One basis on every row: one note under the figure, detached from no row.
  expect(within(tile).getByText("Synthetic.")).toBeVisible();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "-450" })).toBeVisible();
  const head = within(tile)
    .getAllByRole("columnheader")
    .map((item) => item.textContent);
  expect(head.slice(0, 4)).toEqual(["Step", "Amount", "Reporting unit", "Basis and limitation"]);
  expect(
    within(tile)
      .getAllByRole("link", { name: /Source for/ })
      .at(-1),
  ).toHaveAttribute("href", expect.stringContaining("#evidence/"));
});

it("lists the funding dates earliest first and claims no runway the handoff does not state", () => {
  render(liquidityPage(liquidity(BRIDGE, [EVENTS])));
  const dates = screen.getByRole("list", { name: "Funding dates" });
  expect(
    within(dates)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([expect.stringContaining("2025-03-31"), expect.stringContaining("2026")]);
  // The dated lane takes its own row, as on every module.
  expect(screen.getByRole("region", { name: "Funding dates" })).toHaveClass("lg:col-span-12");
  expectOrder();
  const runway = within(screen.getByRole("region", { name: "Cash runway" }));
  expect(runway.getByText("Value not available")).toBeVisible();
  expect(runway.queryByText(/\d+ months/)).toBeNull();
});

it("keeps the full template and gaps for empty and blocked reports", () => {
  const none = entry("CP-2D", [], []);
  render(liquidityPage(none));
  expectOrder();
  expect(
    within(screen.getByRole("region", { name: "Liquidity bridge" })).getByText(
      "Value not available",
    ),
  ).toBeVisible();
  cleanup();
  const stopped = entry(
    "CP-2D",
    [],
    bottomLine("Not assessable: no cash flow statement was supplied."),
  );
  render(liquidityPage(stopped));
  expectOrder();
  expect(
    within(screen.getByRole("region", { name: "Cash runway" })).getByText("Value not available"),
  ).toBeVisible();
});

it("draws no source reference or module code in a bridge step's label or a gap's reason", () => {
  const named = BRIDGE.map((row) => [...row]);
  (named[1] as string[])[0] = "Free cash flow (CP-2G)";
  (named[2] as string[])[0] = "Repayment per indenture.pdf p. 7";
  render(liquidityPage(liquidity(named)));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(within(tile).getByRole("img")).toHaveAccessibleName(/Repayment -450/);
  expect(tile.textContent).not.toMatch(/indenture|CP-2G/);
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(tile.textContent).not.toMatch(/indenture|CP-2G/);
  cleanup();
  const gap = BRIDGE.map((row) => [...row]);
  (gap[1] as string[])[1] = "Not supplied: see cash_flow.xlsx tab 2";
  render(liquidityPage(liquidity(gap)));
  const again = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(again.textContent).not.toMatch(/cash_flow\.xlsx/);
});

it("keeps every step's figure in its own column, on screen whatever the bar's length", () => {
  const full = [
    ["Opening accessible liquidity", "1,000", "US$m", "Synthetic."],
    ["Debt repayment", "-400", "US$m", "Synthetic."],
    ["Closing accessible liquidity", "600", "US$m", "Synthetic."],
  ];
  render(liquidityPage(liquidity(full)));
  const figure = within(screen.getByRole("region", { name: "Liquidity bridge" })).getByRole("img");
  expect([...figure.querySelectorAll("[data-figure]")].map((label) => label.textContent)).toEqual([
    "1,000",
    "-400",
    "600",
  ]);
});

const PROOF = path.resolve(import.meta.dirname, "../../../../../../proof/handoffs/CP-2D.md");

/** proof/handoffs/CP-2D.md as written, with one bridge cell changed; the store then withholds the chart. */
function withheld(row: number, amount: string) {
  const text = readFileSync(PROOF, "utf8").split("\n");
  const at = text.findIndex((line) => line.startsWith("| Opening accessible liquidity |")) + row;
  const cells = (text[at] ?? "").split("|");
  cells[2] = ` ${amount} `;
  text[at] = cells.join("|");
  const made = entry("CP-2D", [], sectionsOf(text.join("\n")));
  made.output.events = [{ lane: "Financing", table: 31, gap: null }];
  return made;
}

it("reads a bridge the store withheld from the handoff and says why it is not drawn", () => {
  render(liquidityPage(withheld(3, "600")));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(within(tile).queryByRole("img")).toBeNull();
  expect(within(tile).getByText(/does not reconcile/)).toBeVisible();
  expect(tile.textContent).not.toMatch(/could not read a liquidity bridge/);
  expect(within(tile).getByRole("link", { name: "Source for Liquidity bridge" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "600" })).toBeVisible();
  cleanup();
  render(liquidityPage(withheld(1, "Not supplied: cash flow not stated")));
  const gap = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(
    within(gap).getByText("Free cash flow is not supplied: cash flow not stated"),
  ).toBeVisible();
  expect(within(gap).queryByText("0")).toBeNull();
});

it("says only that it could not draw a withheld table whose own check passes", () => {
  // The handoff's bridge reconciles, yet no descriptor was published: the page says what it knows.
  render(liquidityPage(withheld(0, "900")));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(within(tile).getByText("This page could not draw this table.")).toBeVisible();
  expect(within(tile).queryByRole("img")).toBeNull();
});

it("keeps each row's own basis in the table view, and lists no detached basis under the figure", () => {
  const mixed = BRIDGE.map((row) => [...row]);
  (mixed[1] as string[])[3] = "Moody's-adjusted.";
  render(liquidityPage(liquidity(mixed)));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(within(tile).queryByText("Moody's-adjusted.")).toBeNull();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  const row = within(tile).getByRole("row", { name: /^Free cash flow/ });
  expect(
    within(row)
      .getAllByRole("cell")
      .map((item) => item.textContent),
  ).toEqual(["120", "$m", "Moody's-adjusted.", expect.any(String)]);
  expect(within(tile).getByRole("row", { name: /^Debt repayment/ })).toHaveTextContent(
    "Synthetic.",
  );
});

it("states a stated gap or a withheld table of another chart the module publishes", () => {
  const made = liquidity(BRIDGE, [EVENTS]);
  made.output.chartGaps = [
    { title: "Cash runway", table: 99, gap: "no monthly cash flow supplied" },
  ];
  render(liquidityPage(made));
  const runway = screen.getByRole("region", { name: "Cash runway" });
  expect(within(runway).getByText("No monthly cash flow supplied")).toBeVisible();
  expectOrder();
});

it("draws a dated lane of three rows on an axis with the run's as-of date", () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: ResizeObserverCallback) {}
      observe(target: Element) {
        this.callback(
          [{ target, contentRect: { width: 1100 } } as unknown as ResizeObserverEntry],
          this,
        );
      }
      unobserve() {}
      disconnect() {}
    },
  );
  const row = (date: string) => [
    date,
    "day",
    "2024-11-07",
    "Synthetic",
    "Scheduled",
    "p.1",
    "Wall",
  ];
  const made = liquidity(BRIDGE, [
    tableSection(
      "Events: Financing",
      table(31, EVENT_HEADERS, [row("2025-03-31"), row("2025-09-30"), row("2026-03-31")]),
    ),
  ]);
  const { container } = render(liquidityPage(made, "2025-06-30"));
  expect(container.querySelector("[data-as-of-rule='2025-06-30']")).not.toBeNull();
  vi.unstubAllGlobals();
});

it("puts a prose-only bridge and funding reason into their named slots", () => {
  const made = entry(
    "CP-2D",
    [],
    sectionsOf(`## Findings

### Chart data: Liquidity bridge

The module could not chart this: no cash flow statement is supplied.

### Events: Financing

No dated financing event is stated for this run.
`),
  );
  render(liquidityPage(made));
  expectOrder();
  const bridge = within(screen.getByRole("region", { name: "Liquidity bridge" }));
  fireEvent.click(bridge.getByText("Chart data: Liquidity bridge", { selector: "summary" }));
  expect(
    bridge.getByText("The module could not chart this: no cash flow statement is supplied."),
  ).toBeVisible();
  const funding = within(screen.getByRole("region", { name: "Funding dates" }));
  fireEvent.click(funding.getByText("Events: Financing", { selector: "summary" }));
  expect(funding.getByText("No dated financing event is stated for this run.")).toBeVisible();
});

it("reads the older months-to-empty register with its own qualifier and trace", () => {
  const older = tableSection(
    "T2E.6 Months to empty",
    table(
      80,
      ["Calculation", "Result", "Cash-Burn Basis", "Source Trace"],
      [
        [
          "Months to Empty",
          "23.46",
          "T2E.5 bridge for the twelve months to 2025-09-30; distorted by the one-off dividend.",
          "calculation L7",
        ],
      ],
    ),
  );
  render(liquidityPage(liquidity(BRIDGE, [older])));
  const runway = within(screen.getByRole("region", { name: "Cash runway" }));
  expect(runway.getByText("23.46 months")).toBeVisible();
  expect(
    runway.getByText(
      "bridge for the twelve months to 2025-09-30; distorted by the one-off dividend.",
    ),
  ).toBeVisible();
  expect(runway.getByRole("link", { name: "Source for Cash runway" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-82$/),
  );
  expect(runway.queryByText(/calculation L7|T2E\.5/i)).toBeNull();
});

it("uses typed zero as stated, and a typed gap takes precedence over the old runway", () => {
  const older = tableSection(
    "T2E.6 Months to empty",
    table(
      80,
      ["Calculation", "Result", "Cash-Burn Basis"],
      [
        [
          "Months to Empty",
          "23.46",
          "T2E.5 bridge for the twelve months to 2025-09-30; distorted by the one-off dividend.",
        ],
      ],
    ),
  );
  const coverage = (value: string) =>
    tableSection(
      "Coverage data",
      table(
        90,
        ["Field", "Period", "Value", "Unit", "Basis"],
        [["runway in months", "FY2025", value, "months", "Operating cash only."]],
      ),
    );
  const { rerender } = render(liquidityPage(liquidity(BRIDGE, [older, coverage("0")])));
  let runway = within(screen.getByRole("region", { name: "Cash runway" }));
  expect(runway.getByText("0 months")).toBeVisible();
  expect(runway.queryByText("23.46 months")).toBeNull();
  rerender(
    liquidityPage(liquidity(BRIDGE, [older, coverage("Not supplied: no minimum cash assessment")])),
  );
  runway = within(screen.getByRole("region", { name: "Cash runway" }));
  expect(runway.queryByText(/0 months|23.46 months/)).toBeNull();
  fireEvent.click(runway.getByRole("button", { name: /Sources/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(/no minimum cash assessment/i);
});

it("keeps a financing event whose date could not be placed, with its source", () => {
  const written = tableSection(
    "Events: Financing",
    table(31, EVENT_HEADERS, [
      [
        "2026",
        "year",
        "2024-11-07",
        "Dated maturity",
        "Scheduled — maturity",
        "Filing p.1",
        "Wall",
      ],
      ["TBD", "unknown", "—", "Unplaced event", "Scheduled — review", "Filing p.2", "Costs"],
    ]),
  );
  const made = liquidity(BRIDGE, [written]);
  delete made.output.events;
  render(liquidityPage(made));
  const funding = within(screen.getByRole("region", { name: "Funding dates" }));
  expect(funding.getByText("Dated maturity")).toBeVisible();
  expect(funding.getByRole("list", { name: /rows not placed/ })).toHaveTextContent(
    "Unplaced event",
  );
  expect(funding.getByRole("link", { name: "Source for Unplaced event" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-34$/),
  );
});

it("holds ambiguous and wrong-unit runway rows without borrowing an older amount", () => {
  const coverage = (rows: string[][]) =>
    tableSection("Coverage data", table(90, ["Field", "Period", "Value", "Unit", "Basis"], rows));
  const days = ["runway in months", "FY2025", "25", "days", "Operating cash only."];
  const { rerender } = render(liquidityPage(liquidity(BRIDGE, [coverage([days])])));
  const runway = () => within(screen.getByRole("region", { name: "Cash runway" }));
  expect(runway().getByText("Value not available")).toBeVisible();
  expect(runway().queryByText(/25 days|25 months/)).toBeNull();
  rerender(
    liquidityPage(
      liquidity(BRIDGE, [
        coverage([
          ["runway in months", "FY2025", "8", "months", ""],
          ["runway in months", "FY2025", "10", "months", ""],
        ]),
      ]),
    ),
  );
  expect(runway().getByText("Value not available")).toBeVisible();
  expect(runway().queryByText(/8 months|10 months/)).toBeNull();
});

// A published gap for the bridge itself: the module's reason in the tile, traced to its table line
// when the gap names one and untraced when it does not.
it.each([
  ["with a gap table line", 22, true],
  ["without a gap table line", undefined, false],
])("draws the liquidity bridge as a stated gap %s", (_name, line, traced) => {
  const made = liquidity(BRIDGE, [EVENTS]);
  made.output.charts = [];
  made.output.chartGaps = [
    { title: "Liquidity bridge", table: line as number, gap: "no opening liquidity supplied" },
  ];
  render(liquidityPage(made));
  const tile = screen.getByRole("region", { name: "Liquidity bridge" });
  expect(within(tile).getByText("No opening liquidity supplied")).toBeVisible();
  const trace = within(tile).queryByRole("link", { name: "Source for Liquidity bridge" });
  if (traced) expect(trace).toHaveAttribute("href", expect.stringContaining("#evidence/"));
  else expect(trace).toBeNull();
});
