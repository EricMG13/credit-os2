import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { EvidenceGaps } from "../EvidenceGaps";
import { Modules } from "../Modules";
import { PublishedTraceProvider } from "../PublishedTrace";
import { ForwardLead, leadPath } from "./cp2g";
import { leadProps, markdownHandoff } from "./lead.fixture";
import { fixtureEntry, retained } from "./markdown.fixture";

afterEach(cleanup);

type Model = ReportView["models"][number];
const run = { folder: "run", issuer: "Issuer", asOf: "2025-03-31" } as PublishedRun;
const snapshot = { chips: {} } as Snapshot;
const LEVERAGE = "Net leverage (net debt / EBITDA)";

const cell = (exact: string) => ({ exact, display: exact, status: "value" });

function columns(group: string) {
  return [
    { label: "FY2025E", group, start: "2024-04-01", end: "2025-03-31" },
    { label: "FY2026E", group, start: "2025-04-01", end: "2026-03-31" },
  ];
}

function output(letter: string, growth = 0.1025, selected = false) {
  const input = {
    years: [
      { year: 2025, start: "2024-04-01", end: "2025-03-31" },
      { year: 2026, start: "2025-04-01", end: "2026-03-31" },
    ],
    currency: "USD",
    base_drivers: { revenue_growth: { values: [growth, 0.07], rationale: "Written base" } },
    upside_drivers: { revenue_growth: { values: [0.1664, 0.07], rationale: "Written upside" } },
  };
  const entry = markdownHandoff(
    "CP-2G",
    [
      "## Findings",
      "### Bottom line",
      "Revenue grows in the published base case.",
      "### Key findings",
      "Lead: The cash figure follows the stated case",
      "Cash improves with higher operating receipts.",
      "### Forecast inputs (machine-readable)",
      "```json",
      JSON.stringify(input),
      "```",
      "### Monitoring register",
      "Original monitoring words.",
    ].join("\n"),
    { id: `run/${letter}.md`, href: `downloads/run/${letter}/CP-2G.md`, sha256: letter.repeat(64) },
  );
  return { ...entry, selected };
}

function model(entry: OutputEntry, amount = "100", upside = true) {
  const base = columns("Base case");
  const downside = columns("Downside case");
  const rows = [
    {
      label: "Revenue",
      band: "P&L",
      kind: "money",
      total: true,
      cells: ["95", amount, "110", "75", "81"].map(cell),
    },
    {
      label: LEVERAGE,
      band: "Credit metrics",
      kind: "multiple",
      total: true,
      cells: ["4.44", "3.33", "3.12", "7.10", "6.23"].map(cell),
    },
  ];
  const cashflow = {
    limits: [],
    units: "USD millions",
    columns: [
      { label: "FY2024", group: "Actual", start: "2023-04-01", end: "2024-03-31" },
      ...base,
      ...downside,
    ],
    rows,
    ...(upside
      ? {
          other: {
            columns: columns("Upside"),
            rows: rows.map((row) => ({
              ...row,
              cells: (row.kind === "money" ? ["145", "161"] : ["2.14", "2.04"]).map(cell),
            })),
          },
        }
      : {}),
  };
  return {
    id: entry.output.id,
    issuerKey: "issuer",
    runId: "run",
    runFolder: "run",
    href: "",
    download: entry.output.href.replace(/CP-2G\.md$/u, "annual.md"),
    sources: [{ output: entry.output.id, sha256: entry.output.sha256, role: "forecast" }],
    cashflow,
  };
}

function view(entries: OutputEntry[], models: Model[]): ReportView {
  return {
    entries,
    models,
    catalogue: undefined,
    lead: undefined,
    modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: entries }],
  };
}

function open(entries: OutputEntry[], models: Model[], output?: string) {
  return render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={entries}
      route="modules"
    >
      <Modules
        snapshot={snapshot}
        run={run}
        view={view(entries, models)}
        module="CP-2G"
        output={output}
      />
    </PublishedTraceProvider>,
  );
}

const assumptions = () =>
  within(screen.getByRole("table", { name: "Forecast assumptions by year" }));
const grid = () => within(screen.getByRole("table", { name: "Forecast grid" }));
// G-10: case chips are radios (ToggleChips), not Segmented buttons
const caseControl = () => within(screen.getByRole("radiogroup", { name: "Case" }));

it("opens one control with the assumptions, statement, waterfall and stress in fixed order", () => {
  const selected = output("a", undefined, true);
  open([selected], [model(selected)]);
  const regions = [
    "Assumptions by case",
    "Forecast grid",
    "Sources and uses",
    "What breaks, and when",
  ].map((name) => screen.getByRole("region", { name }));
  regions.slice(1).forEach((region, index) => {
    expect(regions[index]?.compareDocumentPosition(region)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
  expect(
    caseControl()
      .getAllByRole("radio")
      .map(({ textContent }) => textContent),
  ).toEqual(["Base case", "Upside case", "Downside case", "All"]); // S2 choice: ForecastHeader chip text is the case's full name (S2 report open item)
  expect(assumptions().getByText("10.3%")).toBeVisible();
  expect(grid().getByText("$100m")).toBeVisible();
  expect(grid().getByText("3.33x")).toBeVisible();

  fireEvent.click(caseControl().getByRole("radio", { name: /Upside/ }));
  expect(assumptions().getByText("16.6%")).toBeVisible();
  expect(grid().getByText("$145m")).toBeVisible();
  expect(grid().queryByText("$100m")).toBeNull();

  fireEvent.click(caseControl().getByRole("radio", { name: "All" }));
  expect(grid().getByText("$100m")).toBeVisible();
  expect(grid().getByText("$145m")).toBeVisible();
  expect(screen.getAllByText("Choose a case to see these figures.")).toHaveLength(2);
});

it("binds a saved output to its own model even when the current model is first", () => {
  const current = output("a", 0.1025, true);
  const saved = output("b", 0.2817);
  open([current, saved], [model(current), model(saved, "281")], "1");
  expect(assumptions().getByText("28.2%")).toBeVisible();
  expect(grid().getByText("$281m")).toBeVisible();
  expect(grid().queryByText("$100m")).toBeNull();
});

it("shows a saved output's assumptions and exact source when it has no linked model", () => {
  const current = output("a", 0.1025, true);
  const saved = output("b", 0.2817);
  open([current, saved], [model(current)], "1");
  expect(assumptions().getByText("28.2%")).toBeVisible();
  const region = screen.getByRole("region", { name: "Forecast grid" });
  expect(region).toHaveTextContent("Value not available");
  expect(document.body).not.toHaveTextContent("$100m");
  fireEvent.click(
    assumptions().getByRole("button", { name: "Show sources for Revenue growth assumptions" }),
  );
  const drawer = within(screen.getByRole("dialog"));
  expect(drawer.getByText(/0\.2817/u)).toBeVisible();
  expect(drawer.queryByText(/0\.1025/u)).toBeNull();
  expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    expect.stringContaining("run%2Fb.md"),
  );
});

function forwardWithoutInputs() {
  return markdownHandoff("CP-2G", "## Findings\n### Bottom line\nNeutral.", {
    id: "run/b.md",
    href: "downloads/run/b/CP-2G.md",
    sha256: "b".repeat(64),
  });
}

it("U15-12 replaces wholly uncollected forecast cards with a route to Forecast", () => {
  const selected = forwardWithoutInputs();
  open([selected], []);
  expect(screen.getByText("Neutral.", { exact: true })).toBeVisible();
  expect(screen.getByRole("link", { name: "Open full Forecast tab" })).toHaveAttribute(
    "href",
    "#forecast",
  );
  expect(
    screen.queryAllByRole("region", {
      name: /^(Assumptions by case|Forecast grid|Sources and uses|What breaks, and when)$/,
    }),
  ).toHaveLength(0);
});

it("U15-12 accounts for the uncollected model once in Evidence", () => {
  const selected = forwardWithoutInputs();
  const gaps = (models: Model[]) => (
    <EvidenceGaps
      run={run}
      entries={[selected]}
      module="CP-2G"
      snapshot={snapshot}
      view={view([selected], models)}
    />
  );
  const { rerender } = render(gaps([model(selected)]));
  expect(screen.queryByRole("rowheader", { name: "Model: not in this run" })).toBeNull();

  rerender(gaps([]));
  const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
  const row = ledger.getByRole("row", { name: /Model: not in this run/ });
  expect(within(row).getByRole("rowheader", { name: "Model: not in this run" })).toBeVisible();
  expect(within(row).getByRole("cell", { name: "Forward credit model" })).toBeVisible();
});

it("keeps the statement and assumptions unchanged when the unavailable upside chip is pressed", () => {
  const selected = output("a", undefined, true);
  open([selected], [model(selected, "100", false)]);
  const chip = caseControl().getByRole("radio", { name: /Upside: not in this run/ });
  expect(chip).toHaveAttribute("aria-disabled", "true"); // E-RP-05
  const before = document.body.innerHTML;
  fireEvent.click(chip);
  expect(document.body.innerHTML).toBe(before);
  expect(screen.getByRole("table", { name: "Forecast grid" })).toBeInTheDocument();
});

it("uses the exact legacy publication path when no pin was emitted", () => {
  const selected = output("a", undefined, true);
  open([selected], [{ ...model(selected), sources: [] }]);
  expect(grid().getByText("$100m")).toBeVisible();
});

it("leaves model slots unfilled when a bare digest resolves to two saved outputs", () => {
  const current = output("a", undefined, true);
  const prior = output("b", 0.2817);
  const saved = { ...prior, output: { ...prior.output, sha256: current.output.sha256 } };
  const picked = {
    ...model(current),
    sources: [{ sha256: current.output.sha256, role: "forecast" }],
  };
  open([current, saved], [picked]);
  expect(screen.queryByRole("table", { name: "Forecast grid" })).toBeNull();
  expect(assumptions().getByText("10.3%")).toBeVisible();
});

it("does not use the legacy path if the publication pins a different digest", () => {
  const selected = output("a", undefined, true);
  const published = model(selected);
  open(
    [selected],
    [
      {
        ...published,
        sources: [{ output: selected.output.id, sha256: "c".repeat(64), role: "forecast" }],
      },
    ],
  );
  expect(screen.queryByRole("table", { name: "Forecast grid" })).toBeNull();
});

it("shows exact written upside input values from the retained TransDigm handoff", () => {
  const stored = fixtureEntry(
    "CP-2G",
    retained("tdg_sol_high_2026_11_13", "CP-2G-forecast-block.md"),
  );
  const entry = { ...stored, selected: true, output: { ...stored.output, sha256: "a".repeat(64) } };
  open([entry], []);
  fireEvent.click(caseControl().getByRole("radio", { name: "Upside" }));
  expect(assumptions().getAllByText("16.2%")).toHaveLength(3);
  const revenue = assumptions()
    .getByRole("rowheader", { name: /Revenue growth/ })
    .closest("tr");
  if (!revenue) throw new Error("Missing revenue growth row");
  fireEvent.click(
    within(revenue).getByRole("button", { name: "Show sources for Revenue growth assumptions" }),
  );
  expect(screen.getByRole("dialog")).toHaveTextContent(/"0\.162"/u);
});

it("labels replay calculations and keeps the replay attached to its own output", () => {
  const calculation = output("a", undefined, true);
  const saved = output("b", 0.2817);
  const views = {
    ...view([calculation, saved], []),
    previewForecast: {
      foundationDigest: "f".repeat(64),
      forecastDigest: calculation.output.sha256,
      handoff: calculation,
      calculationLine: 9,
      reconciliation: "Deterministic offline replay.",
      cashflow: model(calculation).cashflow,
    },
  };
  const { rerender } = render(<ForwardLead {...leadProps(calculation)} run={run} view={views} />);
  expect(screen.getByText("Test preview calculation")).toBeVisible();
  expect(grid().getByText("$100m")).toBeVisible();
  rerender(<ForwardLead {...leadProps(saved)} run={run} view={views} />);
  expect(screen.queryByText("Test preview calculation")).toBeNull();
  expect(screen.queryByRole("table", { name: "Forecast grid" })).toBeNull();
  expect(assumptions().getByText("28.2%")).toBeVisible();
});

it("retains authored findings and puts unused passages in Records", () => {
  const selected = output("a", undefined, true);
  open([selected], []);
  const findings = within(screen.getByRole("region", { name: "Findings" }));
  expect(findings.getByText("The cash figure follows the stated case")).toBeVisible();
  expect(findings.getByText("Cash improves with higher operating receipts.")).toBeVisible();
  expect(findings.queryByRole("button", { name: "Read more" })).toBeNull();
  expect(screen.queryByText("Original monitoring words.")).toBeNull();
  const records = within(screen.getByRole("region", { name: "Statements and records" }));
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  expect(records.getByRole("link", { name: "Monitoring register" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
});

it("leaves the fixed slot empty for a blocked handoff", () => {
  const entry = markdownHandoff(
    "CP-2G",
    "## Findings\n### Bottom line\nNot assessable: missing annual inputs.",
  );
  const props = leadProps(entry);
  const { container } = render(<ForwardLead {...props} />);
  expect(container).toBeEmptyDOMElement();
  expect(ForwardLead.slots?.[0]?.read(props)).toBeNull();
});

it("keeps the historical model lead's upside series when the main model lacks that case", () => {
  const entry = output("a");
  expect(leadPath(model(entry))?.cases.map(({ group }) => group)).toEqual([
    "Base case",
    "Downside case",
    "Upside",
  ]);
});

it("keeps the historical model lead's upside when its main cases have gaps", () => {
  const original = model(output("a"));
  const cashflow = {
    ...original.cashflow,
    rows: original.cashflow.rows.map((row) =>
      row.label === LEVERAGE
        ? {
            ...row,
            cells: row.cells.map(() => ({
              status: "na",
              exact: null,
              display: "n.a.",
              reason: "Gap",
            })),
          }
        : row,
    ),
  };
  const held = leadPath({ cashflow });
  expect(held?.cases[0]).toMatchObject({
    group: "Upside",
    points: [{ value: 2.14 }, { value: 2.04 }],
  });
  expect(leadPath({ cashflow: { ...cashflow, other: undefined } })).toBeNull();
});

it("D-03: renders Net leverage by case parity, canonical Forecast cross-link, keeps Findings slot, and wraps wide tables in focusable overflow-x-auto scroll containers", () => {
  const selected = output("a", undefined, true);
  open([selected], [model(selected)]);
  expect(screen.getByRole("region", { name: "Net leverage path" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Net leverage by case" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Findings" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open full Forecast tab" })).toHaveAttribute(
    "href",
    "#forecast",
  );
  const gridRegion = screen.getByRole("region", { name: "Forecast grid table" });
  expect(gridRegion).toHaveAttribute("tabindex", "0");
  expect(gridRegion.className).toContain("overflow-x-auto");
  const assumptionsRegion = screen.getByRole("region", { name: "Assumptions by case table" });
  expect(assumptionsRegion).toHaveAttribute("tabindex", "0");
  expect(assumptionsRegion.className).toContain("overflow-x-auto");
});

it("accounts for the forward model in a handoff-only Evidence view", () => {
  render(<EvidenceGaps run={run} entries={[forwardWithoutInputs()]} module="CP-2G" />);
  const ledger = within(screen.getByRole("table", { name: "Recorded gaps" }));
  expect(ledger.getAllByRole("rowheader", { name: "Model: not in this run" })).toHaveLength(1);
});
