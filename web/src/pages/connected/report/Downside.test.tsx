import { fireEvent, render, screen, within } from "@testing-library/react";
import { evidencePath, type OutputEntry, type Snapshot, type Table } from "../publishedReport";
import { Downside, downsideView, scenarioShareLabel } from "./Downside";
import { PublishedTraceProvider } from "./PublishedTrace";
import { sourceOf, writtenTable } from "./leads/written";

function table(line: number, headers: string[], rows: string[][]): Table {
  return {
    type: "table",
    line,
    headers,
    rows: rows.map((cells, i) => ({ line: line + 2 + i, cells })),
  };
}

function entry(shock: string, stressedCash: string): OutputEntry {
  const cases = table(
    3,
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
      ["c", "Observed period", "0", "0", "LTM to 2025-03-31", "", "", ""],
      [
        "a",
        "Lower margin",
        shock,
        "0",
        "Stress assumption",
        "Funding unchanged",
        "Analyst Interpretation",
        "Medium",
      ],
    ],
  );
  const results = table(
    20,
    ["Metric", "a", "c", "Source"],
    [
      ["Free cash flow (USD millions)", stressedCash, "62.00", "Filing p.1"],
      ["Interest cover (x)", "1.00", "1.70", "Filing p.2"],
    ],
  );
  return {
    output: { module: "CP-2A", id: "bound", label: "Downside", sha256: "hash", href: "file.md" },
    sections: [
      { heading: "T2DS.1 Scenarios", level: 3, line: 2, blocks: [cases] },
      { heading: "T2DS.4 Stressed flows and metrics", level: 3, line: 19, blocks: [results] },
    ],
    selected: true,
  };
}

const tile = () => screen.getByRole("region", { name: "Downside scenarios" });

function typedEntry(): OutputEntry {
  const assumptions = table(
    146,
    [
      "Scenario ID",
      "Period / scope",
      "EBITDA decline fraction s",
      "Cash-interest increase fraction k",
      "Category / confidence",
      "Anchor and omissions",
    ],
    [
      [
        "s00",
        "FY2024, 12 months ended 2024-09-30; fixed close debt and cash",
        "0",
        "0",
        "Analyst Interpretation / Medium; no-shock control",
        "Chosen because FY2024 has all nine inputs on an annual basis.",
      ],
      [
        "s01",
        "Same FY2024 base; shipment delays and some loss of profitable replacement mix",
        "0.1000",
        "0.0259",
        "Analyst Interpretation / Medium",
        "Partial reversal of the FY2024 earnings gain.",
      ],
      [
        "s02",
        "Same FY2024 base; OEM and aftermarket weakening",
        "0.2500",
        "0.0259",
        "Analyst Interpretation / Medium",
        "Identical interest shock isolates the incremental EBITDA effect.",
      ],
      [
        "s03",
        "Same FY2024 base; deeper coincident commercial stress",
        "0.5000",
        "0.0518",
        "Analyst Interpretation / Low",
        "No refinancing, mitigation, hedge waterfall or probability assigned.",
      ],
    ],
  );
  const summary = table(
    74,
    [
      "Case",
      "EBITDA fall / cash-interest increase",
      "Gross / net leverage",
      "EBITDA / cash interest",
      "Free cash flow / carrying debt",
      "Creditor consequence",
    ],
    [
      [
        "FY2024 control",
        "0% / 0%",
        "6.53x / 4.88x",
        "3.29x",
        "USD 1,880 million / 7.56%",
        "Reported-year baseline.",
      ],
      [
        "Shipment and mix stress",
        "10% / 2.59%",
        "7.25x / 5.43x",
        "2.89x",
        "USD 1,468.7078 million / 5.90%",
        "Cash still covers capex and net interest.",
      ],
      [
        "Broader demand stress",
        "25% / 2.59%",
        "8.70x / 6.51x",
        "2.41x",
        "USD 896.7578 million / 3.60%",
        "Cash generation falls below the watch level.",
      ],
      [
        "Deep, synchronized stress",
        "50% / 5.18%",
        "13.05x / 9.77x",
        "1.57x",
        "-USD 86.4844 million / -0.35%",
        "EBITDA still covers modeled cash interest.",
      ],
    ],
  );
  const metrics = table(
    182,
    [
      "Scenario",
      "EBITDA (USD million)",
      "Cash interest (USD million)",
      "FCF (USD million)",
      "Total debt / EBITDA (x)",
      "Net debt / EBITDA (x)",
      "EBITDA / cash interest (x)",
      "FCF / debt (fraction)",
      "Calculation status",
    ],
    [
      [
        "s00",
        "3813",
        "1158",
        "1880",
        "6.525046",
        "4.883032",
        "3.292746",
        "0.075563",
        "Calculated; reconciles to all reported comparator precisions.",
      ],
      [
        "s01",
        "3431.7",
        "1187.9922",
        "1468.7078",
        "7.250051",
        "5.425591",
        "2.888655",
        "0.059032",
        "Calculated; positive denominators.",
      ],
      [
        "s02",
        "2859.75",
        "1187.9922",
        "896.7578",
        "8.700061",
        "6.510709",
        "2.407213",
        "0.036043",
        "Calculated; positive denominators.",
      ],
      [
        "s03",
        "1906.5",
        "1217.9844",
        "-86.4844",
        "13.050092",
        "9.766063",
        "1.565291",
        "-0.003476",
        "Calculated; negative FCF is a valid numerator, not missing.",
      ],
    ],
  );
  return {
    output: { module: "CP-2A", id: "retained", label: "Downside", sha256: "hash", href: "file.md" },
    selected: true,
    sections: [
      { heading: "Downside stress", level: 3, line: 70, blocks: [summary] },
      { heading: "T2DS.1 Scenarios", level: 4, line: 144, blocks: [assumptions] },
      { heading: "T2DS.4 Stressed metrics", level: 4, line: 180, blocks: [metrics] },
    ],
  };
}

it("contains unbroken scenario anchors and scope text within the desktop report", () => {
  const data = downsideView(entry("0.10 (10%)", "50.00"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  const selected = data.cases[1];
  if (!selected) throw new Error("Test scenario missing");
  selected.anchor = `Anchor${"y".repeat(150)}`;
  selected.scope = `Left out ${"z".repeat(150)}`;
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  expect(tile().className).toMatch(/wrap-anywhere/);
});

it("joins cases by identifier and leaves a mismatched currency off that case's axis", () => {
  const data = downsideView(entry("0.10 (10%)", "-1.20 (-EUR 1.20 million)"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  expect(figure.querySelector('[data-bar="62.00"]')).not.toBeNull();
  expect(figure.querySelector('[data-bar^="-1.20"]')).toBeNull();
  expect(figure).toHaveAccessibleName(/Free cash flow.*Lower Margin missing/);
  const cover = within(tile()).getByRole("row", { name: /^Cover/ });
  expect(
    within(cover)
      .getAllByRole("cell")
      .slice(0, 2)
      .map((item) => item.textContent),
  ).toEqual(["1.70x", "1.00x"]);
  expect(within(cover).getByRole("link", { name: "Source for Cover" })).toHaveAttribute(
    "href",
    "#evidence/0-23",
  );
  expect(
    within(tile()).getByRole("link", { name: "Source for Stressed flows and credit metrics" }),
  ).toHaveAttribute("href", "#evidence/0-20");
  expect(data.matrix.rows[0]?.cells[1]).toBe("-1.20 (-EUR 1.20 million)");
});

it("draws every case on the measure’s scale from zero, with compact labels and the control marked", () => {
  const data = downsideView(entry("0.10 (10%)", "50.00"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  expect(figure).toHaveAccessibleName(
    /Free cash flow.*Observed Period \(control\) \$62m.*Lower Margin \$50m/,
  );
  for (const text of ["$62m", "$50m", "1.70x", "1.00x"])
    expect(within(figure).getByText(text)).toBeInTheDocument();
  const bars = [...figure.querySelectorAll("[data-bar]")].map((bar) =>
    bar.getAttribute("data-bar"),
  );
  expect(bars).toEqual(["62.00", "50.00", "1.70", "1.00"]);
  expect(figure.querySelector('[data-bar="62.00"]')).toHaveStyle({ left: "0%", width: "100%" });
  expect(within(figure).getAllByText("control")).toHaveLength(2);
});

it.each(["0", "0.10 (25%)"])(
  "keeps the source table when the control or shock is ambiguous (%s)",
  (shock) => {
    const data = downsideView(entry(shock, "10"));
    expect(data?.cases).toEqual([]);
    expect(data?.matrix.rows).toHaveLength(2);
    if (!data) throw new Error("matrix was rejected");
    render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
    expect(within(tile()).queryByRole("img")).toBeNull();
    expect(
      within(tile()).getByText(
        "This page could not read a unique control and named cases for these results.",
      ),
    ).toBeVisible();
    fireEvent.click(within(tile()).getByRole("button", { name: "Table" }));
    expect(within(tile()).getByRole("cell", { name: "10" })).toBeVisible();
  },
);

it("keeps the comparison on the owning output", () => {
  const source = entry("0.10", "10");
  expect(downsideView({ ...source, output: { ...source.output, module: "CP-2G" } })).toBeNull();
});

it("does not plot a module marked not established", () => {
  const source = entry("0.10", "10");
  expect(
    downsideView({
      ...source,
      output: { ...source.output, state: { established: false, declared: null } },
    }),
  ).toBeNull();
});

it("shows the EBITDA and cash-interest assumptions together across cases", () => {
  const data = downsideView(entry("0.10 (10%)", "10"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/${String(line)}`} />);
  const table = within(tile()).getByRole("table", { name: "Scenario comparison" });
  expect(
    within(table)
      .getAllByRole("columnheader")
      .map((cell) => cell.textContent),
  ).toEqual(["Measure", "Observed Period", "Lower Margin", "Source"]);
  const [control, stress] = within(
    within(table).getByRole("row", { name: /Assumptions/ }),
  ).getAllByRole("cell");
  expect(control).toHaveTextContent("EBITDA decline 0.0%Cash-interest increase 0.0%");
  expect(stress).toHaveTextContent("EBITDA decline 10.0%Cash-interest increase 0.0%");
});

it("opens one assumptions trace with each case's written shock and scope", () => {
  const source = entry("0.1037", "10");
  source.output.sha256 = "a".repeat(64);
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(
    <PublishedTraceProvider
      snapshot={{ chips: {} } as Snapshot}
      folder="case"
      entries={[source]}
      route="modules"
    >
      <Downside data={data} href={(line) => evidencePath("case", source, line)} />
    </PublishedTraceProvider>,
  );
  const row = within(tile()).getByRole("row", { name: /^Assumptions/ });
  expect(row).toHaveTextContent("10.4%");
  fireEvent.click(within(row).getByRole("button", { name: "Show sources for Assumptions" }));
  const pane = within(screen.getByRole("dialog"));
  pane.getByText("Written figures · 2 rows").click();
  expect(pane.getByText("0.1037")).toBeVisible();
  expect(pane.getByText("Funding unchanged")).toBeVisible();
  expect(pane.getByText("LTM to 2025-03-31")).toBeVisible();
});

// D-18: the chart draws whole millions, so its own pane keeps the figure as the handoff wrote it.
it("keeps a chart's money figure as written in the chart's source pane", () => {
  const source = entry("0.10", "-5.1250 (−USD 5.13 million)");
  source.output.sha256 = "a".repeat(64);
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(
    <PublishedTraceProvider
      snapshot={{ chips: {} } as Snapshot}
      folder="case"
      entries={[source]}
      route="modules"
    >
      <Downside data={data} href={(line) => evidencePath("case", source, line)} />
    </PublishedTraceProvider>,
  );
  expect(within(tile()).getByRole("img")).toHaveAccessibleName(/Lower Margin –\$5m/);
  fireEvent.click(
    within(tile()).getByRole("button", {
      name: "Show sources for Stressed flows and credit metrics",
    }),
  );
  const pane = within(screen.getByRole("dialog"));
  pane.getByText("Written figures · 2 rows").click();
  expect(pane.getByText("-5.1250 (−USD 5.13 million)")).toBeVisible();
});

it("leaves the cover row unfilled when the handoff gives two different cover bases", () => {
  const source = entry("0.10", "50.00");
  const matrix = source.sections[1]?.blocks[0];
  if (matrix?.type !== "table") throw new Error("results missing");
  matrix.rows.push({ line: 24, cells: ["All-in cover (x)", "1,25", "2,10", "Filing p.2"] });
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const row = within(tile()).getByRole("row", { name: /^Cover/ });
  expect(within(row).getAllByText("–")).toHaveLength(2);
  expect(within(row).getByRole("link", { name: "Source for Cover" })).toHaveAttribute(
    "href",
    "#evidence/0-20",
  );
  expect(within(tile()).getByRole("img")).toHaveAccessibleName(
    /All-in cover \(x\).*2\.10x.*1\.25x/,
  );
});

it("keeps the exported share label's base behaviour: a negative share is returned as written", () => {
  expect(scenarioShareLabel("-0.05")).toBe("-0.05");
  expect(scenarioShareLabel("-0.025")).toBe("-0.025");
  expect(scenarioShareLabel("−0.1234")).toBe("−0.1234");
  expect(scenarioShareLabel("0.025")).toBe("2.5%");
  expect(scenarioShareLabel("0.10 (10%)")).toBe("10%");
  expect(scenarioShareLabel("-1.5")).toBe("-1.5");
  expect(scenarioShareLabel("-x")).toBe("-x");
});

it("includes all cases and links the assumptions row to the full written register", () => {
  const source = entry("0.10 (10%)", "50.00");
  const register = source.sections[0]?.blocks[0];
  if (register?.type !== "table") throw new Error("scenario register missing");
  register.rows.push({
    line: 7,
    cells: ["b", "Deeper cut", "0.2 (20%)", "0.0259", "Stress assumption", "", "", ""],
  });
  const results = source.sections[1]?.blocks[0];
  if (results?.type !== "table") throw new Error("results missing");
  results.headers = ["Metric", "a", "b", "c", "Source"];
  results.rows = [
    { line: 22, cells: ["Free cash flow (USD millions)", "50.00", "40.00", "62.00", "Filing p.1"] },
  ];
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  expect(within(tile()).getByRole("columnheader", { name: "Lower Margin" })).toBeVisible();
  expect(within(tile()).getByRole("columnheader", { name: "Deeper Cut" })).toBeVisible();
  const row = within(tile()).getByRole("row", { name: /Assumptions/ });
  expect(row).toHaveTextContent("EBITDA decline 20.0%Cash-interest increase 2.6%");
  expect(within(row).getByRole("link", { name: "Source for Assumptions" })).toHaveAttribute(
    "href",
    "#evidence/0-3",
  );
});

it("draws a scenario named with a module code by the module's name, never the raw code", () => {
  const source = entry("0.10 (10%)", "50.00");
  const register = source.sections[0]?.blocks[0];
  if (register?.type !== "table") throw new Error("scenario register missing");
  const stress = register.rows[1];
  if (!stress) throw new Error("stress row missing");
  stress.cells[1] = "Stress CP-2G";
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  expect(tile().textContent).not.toMatch(/CP-2G/);
  expect(within(tile()).getByRole("img").getAttribute("aria-label")).not.toMatch(/CP-2G/);
  expect(
    within(tile()).getByRole("columnheader", { name: "Stress Forward Credit Model" }),
  ).toBeVisible();
});

it("reads the stressed metrics and scenarios under the headings the real handoffs use", () => {
  const source = entry("0.10 (10%)", "50.00");
  const [cases, results] = source.sections;
  if (!cases || !results) throw new Error("sections missing");
  cases.heading = "T2DS.1 — Scenarios";
  results.heading = "T2DS.4 — Stressed metrics";
  const data = downsideView(source);
  expect(data?.cases.map(({ id }) => id)).toEqual(["c", "a"]);
  expect(data?.matrix.line).toBe(20);
  // A heading that only mentions the id further on is not the register.
  cases.heading = "Notes on T2DS.1 — Scenarios";
  expect(downsideView(source)?.cases).toEqual([]);
});

it("reads retained CP-2A scenario and metric registers without losing units, signs, or precision", () => {
  const data = downsideView(typedEntry());
  if (!data) throw new Error("retained CP-2A tables were rejected");
  expect(data.cases.map(({ name }) => name)).toEqual([
    "FY2024 control",
    "Shipment and mix stress",
    "Broader demand stress",
    "Deep, synchronized stress",
  ]);
  expect(data.cases.map(({ decline, interest }) => [decline, interest])).toEqual([
    ["0", "0"],
    ["0.1000", "0.0259"],
    ["0.2500", "0.0259"],
    ["0.5000", "0.0518"],
  ]);
  expect(data.matrix.rows.map(({ cells }) => cells[0])).toEqual([
    "EBITDA (USD million)",
    "Cash interest (USD million)",
    "FCF (USD million)",
    "Total debt / EBITDA (x)",
    "Net debt / EBITDA (x)",
    "EBITDA / cash interest (x)",
    "FCF / debt (fraction)",
    "Calculation status",
  ]);
  expect(data.matrix.rows[2]?.cells).toContain("-86.4844");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  expect(figure).toHaveAccessibleName(/FCF \(\$m\).*Deep, Synchronized Stress –\$86m/);
  expect(figure).not.toHaveAccessibleName(/s00|s01|s02|s03/);
  expect(within(figure).getByText("7.25x")).toBeVisible();
  expect(within(figure).getByText("–0.3%")).toBeVisible();
  const row = within(tile()).getByRole("row", { name: /FCF \/ debt/ });
  expect(within(row).getByText("(0.3%)")).toBeVisible();
  expect(within(row).getByRole("link", { name: "Source for FCF / debt" })).toHaveAttribute(
    "href",
    "#evidence/0-182",
  );
  expect(figure.querySelector('[data-bar="-86.4844"]')).not.toBeNull();
  expect(tile()).not.toHaveTextContent(/Calculation status|negative FCF is a valid numerator/);
});

it("reads typed T2DS.1 cases the same with an added Designation column", () => {
  const plain = downsideView(typedEntry());
  const source = typedEntry();
  const register = source.sections[1]?.blocks[0];
  if (register?.type !== "table") throw new Error("scenario register missing");
  register.headers.splice(1, 0, "Designation");
  const labels = ["Control", "Sensitivity", "Downside", "Sensitivity"];
  register.rows.forEach(({ cells }, at) => cells.splice(1, 0, labels[at] ?? ""));
  const data = downsideView(source);
  expect(plain?.cases.length).toBe(4);
  expect(data?.cases).toEqual(plain?.cases);
});

it("does not attach a rounded summary label to a different exact shock pair", () => {
  const source = typedEntry();
  const register = source.sections[1]?.blocks[0];
  if (register?.type !== "table") throw new Error("scenario register missing");
  const shipment = register.rows[1];
  if (!shipment) throw new Error("shipment scenario missing");
  shipment.cells[2] = "0.10000000005";
  expect(downsideView(source)?.cases).toEqual([]);
});

it("keeps the known bar when another case has a written gap", () => {
  const data = downsideView(entry("0.10 (10%)", "Not calculated: net debt is missing"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const chart = within(tile()).getByRole("img");
  expect(chart).toHaveAccessibleName(
    /Free cash flow.*Observed Period \(control\) \$62m, Lower Margin missing/,
  );
  expect(chart.querySelector('[data-bar="62.00"]')).not.toBeNull();
  expect(chart.querySelector('[data-bar^="Not calculated"]')).toBeNull();
  expect(tile()).not.toHaveTextContent("net debt is missing");
});

it("gives a written table cell that reads as nothing as missing, not an empty string", () => {
  const written = writtenTable(
    sourceOf(table(3, ["Measure", "Value"], [["Leverage", "**"]])),
    (line) => `#evidence/${String(line)}`,
  );
  expect(written?.rows[0]?.cells).toEqual([null]);
});

it("shows control and stress confidence side by side and traces their original wording", () => {
  const source = entry("0.10 (10%)", "50.00");
  const control = source.sections[0]?.blocks[0];
  if (control?.type !== "table" || !control.rows[0]) throw new Error("scenario table missing");
  control.rows[0].cells = [
    "c",
    "Observed period",
    "0",
    "0",
    "LTM to 2025-03-31",
    "No forward view",
    "Documentary Fact",
    "High",
  ];
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const row = within(tile()).getByRole("row", { name: /Basis · confidence/ });
  expect(within(row).getByText("Documentary Fact · High")).toBeVisible();
  expect(within(row).getByText("Analyst Interpretation · Medium")).toBeVisible();
  expect(within(row).getByRole("link", { name: "Source for Basis · confidence" })).toHaveAttribute(
    "href",
    "#evidence/0-3",
  );
  expect(tile()).not.toHaveTextContent(/No forward view|Funding unchanged/);
  expect(data.control?.scope).toBe("No forward view");
});

// Redo D-35 uses one severity palette for the bars and keeps the named case markers.
it("uses the same control and stress severity across panels and keeps each case marker", () => {
  const data = downsideView(entry("0.10 (10%)", "50.00"));
  if (!data) throw new Error("Test scenario matrix was rejected");
  const { container } = render(
    <Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />,
  );
  const figure = within(tile()).getByRole("img");
  const control = figure.querySelector('[data-bar="62.00"]');
  const stressed = figure.querySelector('[data-bar="50.00"]');
  expect(control).toHaveAttribute("data-severity", "control");
  expect(stressed).toHaveAttribute("data-severity", "stress");
  expect(figure.querySelector('[data-bar="1.70"]')).toHaveAttribute("data-severity", "control");
  expect(figure.querySelector('[data-bar="1.00"]')).toHaveAttribute("data-severity", "stress");
  const entries = [...container.querySelectorAll('[data-part="legend"] li')];
  expect(entries.map((item) => item.textContent)).toEqual([
    "Observed Period (control)",
    "Lower Margin",
  ]);
  expect(entries.map((item) => item.getAttribute("data-legend"))).toEqual(["dot", "square"]);
  // Each panel row carries the case's marker before its name.
  expect(figure.querySelectorAll('[data-swatch="dot"]')).toHaveLength(2);
  expect(figure.querySelectorAll('[data-swatch="square"]')).toHaveLength(2);
  expect(tile().innerHTML).not.toMatch(/better-mark|worse-mark|scale-better|scale-worse/);
  expect(tile().innerHTML).not.toContain("✕");
  // The old role colours are gone: no blue, plum or grey bar for control / chosen / other.
  expect(figure.innerHTML).not.toMatch(/bg-chart-[123]/);
});

it("does not repeat the control in the legend when the case's name already says control", () => {
  const source = entry("0.10 (10%)", "50.00");
  const first = source.sections[0]?.blocks[0];
  if (first?.type !== "table") throw new Error("fixture changed");
  const row = first.rows[0];
  if (row) row.cells[1] = "Control case";
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  const { container } = render(
    <Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />,
  );
  const entries = [...container.querySelectorAll('[data-part="legend"] li')];
  expect(entries[0]?.textContent).toBe("Control Case");
});

// Colour-signal-build ruling R2/C6 (review): a legend of cases keys panels, so none without a panel.
it("shows no case legend when no measure of the results can be placed", () => {
  const source = entry("0.10 (10%)", "50.00");
  const results = source.sections[1]?.blocks[0];
  if (results?.type !== "table") throw new Error("fixture changed");
  results.rows = results.rows.map((row) => ({
    ...row,
    cells: row.cells.map((cell, at) => (at === 1 || at === 2 ? "Not supplied" : cell)),
  }));
  const data = downsideView(source);
  if (!data) throw new Error("Test scenario matrix was rejected");
  const { container } = render(
    <Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />,
  );
  expect(
    within(tile()).getByText(
      "This page could not place any measure of these results on one stated basis.",
    ),
  ).toBeVisible();
  expect(container.querySelector('[data-part="legend"]')).toBeNull();
});

it("reads the scenarios by header, so a Designation column after Name changes no case", () => {
  const plain = entry("0.10 (10%)", "50.00");
  const designated = structuredClone(plain);
  const register = designated.sections[0]?.blocks[0] as Table;
  register.headers.splice(2, 0, "Designation");
  register.rows.forEach((row, i) => row.cells.splice(2, 0, i === 0 ? "Control" : "Downside"));
  const view = downsideView(designated);
  expect(
    view?.cases.map(({ id, name, decline, interest, anchor, confidence }) => [
      id,
      name,
      decline,
      interest,
      anchor,
      confidence,
    ]),
  ).toEqual([
    ["c", "Observed period", "0", "0", "LTM to 2025-03-31", ""],
    ["a", "Lower margin", "0.10 (10%)", "0", "Stress assumption", "Medium"],
  ]);
  expect(view?.cases).toEqual(downsideView(plain)?.cases);
  expect(view?.control?.id).toBe("c");
});

it("resolves T2DS.1 by tableId under a reworded heading and rejects T2DS.10 prefix collisions", () => {
  const source = entry("0.10 (10%)", "50.00");
  const casesSection = source.sections[0];
  const casesBlock = casesSection?.blocks[0];
  if (!casesSection || casesBlock?.type !== "table") throw new Error("scenario table missing");
  casesSection.heading = "Scenarios";
  casesBlock.tableId = "T2DS.1";

  const data = downsideView(source);
  if (!data) throw new Error("reworded tableId T2DS.1 was rejected");
  expect(data.cases.map(({ id }) => id)).toEqual(["c", "a"]);
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  expect(within(tile()).getByRole("columnheader", { name: "Lower Margin" })).toBeVisible();
  expect(within(tile()).getByRole("img")).toHaveAccessibleName(
    /Free cash flow.*Observed Period \(control\) \$62m.*Lower Margin \$50m/,
  );

  casesBlock.tableId = "T2DS.10";
  expect(downsideView(source)?.cases).toEqual([]);
});

function alsnDownsideEntry(
  fcfCells = ["0.2071 (20.71%)", "0.1950 (19.50%)", "0.1834 (18.34%)", "0.1420 (14.20%)"],
): OutputEntry {
  const scenarios = table(
    265,
    [
      "Scenario ID",
      "Name",
      "Designation",
      "EBITDA decline (s)",
      "Cash-interest increase (k)",
      "Anchor",
      "What the assumption leaves out",
      "Category",
      "Confidence",
      "Source",
    ],
    [
      [
        "S0",
        "Unstressed control",
        "Control",
        "0",
        "0",
        "Reported LTM Q3 2026 base",
        "Not applicable",
        "Documentary Fact",
        "High",
        "Financial foundation (CP-1)",
      ],
      [
        "S1",
        "Off-Highway repeat slip",
        "Sensitivity",
        "0.0403 (4.03%)",
        "0",
        "Off-Highway EBITDA fall",
        "Legacy flat",
        "Analyst Interpretation",
        "Medium",
        "calculation D3",
      ],
      [
        "S2",
        "Legacy soft-year repeat",
        "Sensitivity",
        "0.0786 (7.86%)",
        "0",
        "FY2025 reported EBITDA decline",
        "Off-Highway behaviour",
        "Analyst Interpretation",
        "Medium",
        "Earnings changes (CP-1B)",
      ],
      [
        "S3",
        "Synchronised downturn with rate rise",
        "Downside",
        "0.2019 (20.19%)",
        "0.0918 (9.18%)",
        "Off-Highway Q2 to Q3 EBITDA fall",
        "Legacy margin resilience",
        "Analyst Interpretation",
        "Medium",
        "calculation D2",
      ],
    ],
  );
  const metrics = table(
    301,
    [
      "Scenario ID",
      "Name",
      "Gross leverage (x)",
      "Net leverage (x)",
      "Interest cover (x)",
      "FCF / debt",
      "Source",
    ],
    [
      ["S0", "Unstressed control", "3.31", "2.90", "6.55", fcfCells[0] ?? "", "CP-1"],
      ["S1", "Off-Highway repeat slip", "3.45", "3.02", "6.28", fcfCells[1] ?? "", "calc D15"],
      ["S2", "Legacy soft-year repeat", "3.60", "3.15", "6.03", fcfCells[2] ?? "", "calc D19"],
      [
        "S3",
        "Synchronised downturn with rate rise",
        "4.15",
        "3.64",
        "4.79",
        fcfCells[3] ?? "",
        "calc D23",
      ],
    ],
  );
  return {
    output: { module: "CP-2A", id: "alsn", label: "Downside", sha256: "hash", href: "CP-2A.md" },
    selected: true,
    sections: [
      { heading: "T2DS.1 Scenarios", level: 4, line: 264, blocks: [scenarios] },
      { heading: "T2DS.4 Stressed metrics", level: 4, line: 300, blocks: [metrics] },
    ],
  };
}

it("reads ALSN T2DS.4 Stressed metrics and T2DS.1 Scenarios, plotting S0-S3 with exact parenthetical FCF/debt", () => {
  const data = downsideView(alsnDownsideEntry());
  if (!data) throw new Error("ALSN T2DS.4 Stressed metrics was rejected");
  expect(data.control?.id).toBe("S0");
  expect(data.cases.map(({ id }) => id)).toEqual(["S0", "S1", "S2", "S3"]);
  expect(data.matrix.rows.map(({ cells }) => cells[0])).toEqual([
    "Gross leverage (x)",
    "Net leverage (x)",
    "Interest cover (x)",
    "FCF / debt",
  ]);
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  for (const text of ["3.31x", "4.15x", "2.90x", "3.64x", "6.55x", "4.79x", "20.7%", "14.2%"]) {
    expect(within(figure).getAllByText(text).length).toBeGreaterThanOrEqual(1);
  }
  expect(figure.querySelector('[data-bar="0.2071 (20.71%)"]')).not.toBeNull();
  expect(figure.querySelector('[data-bar="0.1420 (14.20%)"]')).not.toBeNull();
  const fcfRow = within(tile()).getByRole("row", { name: /^FCF \/ debt/ });
  expect(
    within(fcfRow)
      .getAllByRole("cell")
      .slice(0, 4)
      .map((cell) => cell.textContent),
  ).toEqual(["20.7%", "19.5%", "18.3%", "14.2%"]);
});

it("rejects mismatched parenthetical and bare FCF/debt cells in T2DS.4 Stressed metrics", () => {
  const data = downsideView(
    alsnDownsideEntry(["0.2071 (20.71%)", "0.10 (25%)", "0.1834", "0.1420 (14.20%)"]),
  );
  if (!data) throw new Error("ALSN T2DS.4 Stressed metrics was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  expect(figure.querySelector('[data-bar="0.2071 (20.71%)"]')).not.toBeNull();
  expect(figure.querySelector('[data-bar="0.10 (25%)"]')).toBeNull();
  expect(figure.querySelector('[data-bar="0.1834"]')).toBeNull();
  const fcfRow = within(tile()).getByRole("row", { name: /^FCF \/ debt/ });
  expect(
    within(fcfRow)
      .getAllByRole("cell")
      .slice(0, 4)
      .map((cell) => cell.textContent),
  ).toEqual(["20.7%", "–Value not available", "–Value not available", "14.2%"]);
});

it("keeps percentage values like 14.2% nowrap and drops redundant Interest cover basis under Cover", () => {
  const data = downsideView(alsnDownsideEntry());
  if (!data) throw new Error("ALSN T2DS.4 Stressed metrics was rejected");
  render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
  const figure = within(tile()).getByRole("img");
  for (const pct of ["20.7%", "19.5%", "18.3%", "14.2%"]) {
    const figureLabels = within(figure).getAllByText(pct);
    for (const label of figureLabels) {
      expect(label).toHaveClass("whitespace-nowrap");
      expect(label).not.toHaveClass("wrap-anywhere");
    }
  }
  const fcfRow = within(tile()).getByRole("row", { name: /^FCF \/ debt/ });
  for (const pct of ["20.7%", "14.2%"]) {
    expect(within(fcfRow).getByText(pct)).toHaveClass("whitespace-nowrap");
  }
  const coverRow = within(tile()).getByRole("row", { name: /^Cover/ });
  const coverHeader = within(coverRow).getByRole("rowheader");
  expect(coverHeader).toHaveTextContent(/^Cover$/);
  expect(coverHeader).not.toHaveTextContent(/Interest cover/);
});
