// D165: where a purpose report's looked-for table is not written, the module registers that hold the
// information are drawn, their own columns as written, without register ids. SYNTHETIC rows; register
// ids and columns follow the CP-2A, CP-2D and CP-3C method step files.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { context, open, publication, table, text } from "./purposeReport.fixture";

afterEach(cleanup);

function report(pathway: string, module: string, sections: ReturnType<typeof table>[]) {
  const { snapshot, run, add } = publication(pathway);
  run.issuer = "Synthetic Borrower";
  add(module, [context("Findings"), text("Bottom line", "The case is described."), ...sections]);
  return { snapshot, add };
}

const SCENARIOS = table(
  "T2DS.1 Scenarios",
  ["Scenario ID", "Name", "EBITDA decline s"],
  [["s01", "Cost shock", "0.1 (10%)"]],
);
const METRICS = table(
  "T2DS.4 Stressed flows and metrics",
  ["Metric", "s01", "Source"],
  [["Stressed FCF (USD millions)", "-5.1250 (T2DS.3.r01)", "Filing p.2"]],
  40,
);
const BREAKS = table(
  "T2DS.6 — Break points",
  ["Break ID", "Break", "EBITDA decline at break"],
  [["B1", "FCF reaches zero", "0.10 (10%)"]],
  60,
);

it("draws the downside registers where no stress or break-point table is written", () => {
  const { snapshot } = report("distressed_restructuring", "CP-2A", [SCENARIOS, METRICS, BREAKS]);
  const { container } = open(snapshot, "distressed-restructuring");
  for (const name of ["Stress scenarios", "Stressed flows and metrics", "Break points"])
    expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  expect(screen.getByRole("columnheader", { name: "Scenario" })).toBeInTheDocument();
  for (const name of ["Cost shock", "-5.1250", "0.10 (10%)"])
    expect(screen.getByRole("cell", { name })).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/T2DS|Scenario ID|Break ID|B1|Filing/);
  expect(container.textContent).not.toMatch(/No (?:downside stress|break points) table/);
});

it("keeps a written table in place of the register that holds the same information", () => {
  const written = table("Downside stress", ["Case", "FCF (EUR m)"], [["Severe", "-120"]], 80);
  const { snapshot } = report("distressed_restructuring", "CP-2A", [written, METRICS]);
  open(snapshot, "distressed-restructuring");
  expect(screen.getByRole("cell", { name: "-120" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Stressed flows and metrics" })).toBeNull();
  expect(screen.getByText("No break points table is shown in this report.")).toBeVisible();
});

it("draws the liquidity and maturity registers and names the absent one", () => {
  const { snapshot, add } = report("covenant_refinancing", "CP-2D", [
    table(
      "T2E.5 — 12-Month Liquidity Bridge",
      ["Bridge Item", "Amount", "Currency and Scale", "Source Trace"],
      [["Beginning accessible liquidity", "400", "USD m", "S1"]],
    ),
  ]);
  add("CP-3C", [
    context("Findings"),
    table(
      "T3D.2 Instrument maturity register",
      ["Instrument", "Amount", "Currency", "Scale", "Maturity Date"],
      [["Term loan", "100.00", "USD", "millions", "2027-03-31"]],
    ),
  ]);
  const { container } = open(snapshot, "covenant-refinancing");
  for (const name of ["Liquidity bridge", "Instrument maturities"])
    expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  for (const name of ["400", "100.00", "2027-03-31"])
    expect(screen.getByRole("cell", { name })).toBeInTheDocument();
  expect(screen.getByText("No cash runway table is shown in this report.")).toBeVisible();
  expect(container.textContent).not.toMatch(
    /T2E|T3D|No (?:refinancing need by maturity|liquidity and cash runway) table/,
  );
});

it("states the gap when the register under the id holds other columns", () => {
  const { snapshot } = report("covenant_refinancing", "CP-3C", [
    table("T3D.2 - Register", ["Item", "Value"], [["Observed", "Not supplied: nothing"]]),
  ]);
  open(snapshot, "covenant-refinancing");
  expect(
    screen.getByText("No refinancing need by maturity table is shown in this report."),
  ).toBeVisible();
});

function bridge(rows: string[][]) {
  const headers = ["Bridge Item", "Amount", "Source / Calculation"];
  return table("T2E.5 — 12-Month Liquidity Bridge", headers, rows);
}
const CELLS_WITHHELD = /in the cells of this table that read .Withheld/;

it("never draws a register cell that still names a register row, and says cells are withheld", () => {
  const rows = [
    ["Beginning accessible liquidity", "400", "Sum of T2E.2.r01 and T2E.2.r02"],
    ["Cash taxes", "8 (T2E.3.r05)", "Reported"],
  ];
  const { snapshot } = report("covenant_refinancing", "CP-2D", [bridge(rows)]);
  const { container } = open(snapshot, "covenant-refinancing");
  expect(container.textContent).not.toMatch(/T2E/);
  expect(screen.getByRole("cell", { name: "8" })).toBeInTheDocument();
  expect(screen.queryByRole("cell", { name: "400" })).toBeNull();
  expect(screen.getAllByRole("cell", { name: "Withheld" })).toHaveLength(2);
  expect(screen.getByText(CELLS_WITHHELD)).toBeVisible();
});

it("leaves out a register note that names a register row, and withholds what it qualifies", () => {
  const noted = bridge([["Cash taxes", "8", "Reported"]]);
  noted.blocks.push({ type: "text", line: 28, end: 28, text: "Opening cash ties to T2E.2.r01." });
  const { snapshot } = report("covenant_refinancing", "CP-2D", [noted]);
  const { container } = open(snapshot, "covenant-refinancing");
  expect(container.textContent).not.toMatch(/T2E|Opening cash ties/);
  expect(screen.queryByRole("cell", { name: "8" })).toBeNull();
  expect(screen.getByText(CELLS_WITHHELD)).toBeVisible();
});

it("treats a register with zero displayable columns as missing without emitting an orphan heading", () => {
  const sourceOnly = table("T2DS.6 — Break points", ["Source"], [["Filing p.4"]], 40);
  const { snapshot } = report("distressed_restructuring", "CP-2A", [SCENARIOS, sourceOnly]);
  open(snapshot, "distressed-restructuring");
  expect(screen.getAllByRole("table")).toHaveLength(1);
  expect(screen.queryByRole("heading", { name: "Break points" })).toBeNull();
  expect(screen.getByText("No break points table is shown in this report.")).toBeVisible();
});

it("never draws a register table or prompt text from hidden Request sections", () => {
  const { snapshot, run, add } = publication("distressed_restructuring");
  run.issuer = "Synthetic Borrower";
  add("CP-2A", [
    context("Request"),
    {
      heading: "T2DS.1 Scenarios",
      level: 4,
      line: 4,
      blocks: [
        {
          type: "text",
          line: 5,
          end: 5,
          text: "Prompt instruction inside Request register section.",
        },
        {
          type: "table",
          line: 6,
          headers: ["Scenario ID", "Name", "EBITDA decline s"],
          rows: [{ line: 8, cells: ["s01", "Internal prompt scenario", "0.25"] }],
        },
      ],
    },
    context("Findings", 12),
    text("Bottom line", "Downside assessment is limited.", 14),
  ]);
  const { container } = open(snapshot, "distressed-restructuring");
  expect(container.textContent).not.toContain("Internal prompt scenario");
  expect(container.textContent).not.toContain(
    "Prompt instruction inside Request register section.",
  );
  expect(screen.getByText("No downside stress table is shown in this report.")).toBeVisible();
});
