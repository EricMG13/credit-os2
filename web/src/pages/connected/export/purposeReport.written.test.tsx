// D155: a purpose report prints from the modules' own tables and passages as written, and names any
// exhibit it does not show. SYNTHETIC publications; headings and columns follow the producers
// (cp3c.py T3D.1, the CP-3C `### Funding gap` register).
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { context, date, open, publication, table, text } from "./purposeReport.fixture";

afterEach(cleanup);

/** A publication whose module handoffs open with `## Findings`. */
function findings(pathway: string) {
  const built = publication(pathway);
  built.run.issuer = "Synthetic Borrower";
  return {
    ...built,
    add: (module: string, sections: Parameters<typeof built.add>[1]) => {
      const { id } = built.add(module, [context("Findings"), ...sections]);
      return built.snapshot.workspace.outputs[id];
    },
  };
}

const MATURITY = [
  "Facility",
  "Principal (US$ m)",
  "Maturity date",
  `Months from ${date}`,
  "Inside CP-2D horizon",
  "Refinancing need (US$ m)",
];

it("prints the current producer's maturity table and funding-gap register as written", () => {
  const { snapshot, add } = findings("covenant_refinancing");
  const maturities = table("Refinancing need by maturity", MATURITY, [
    ["Term loan (F1)", "100.00", "2027-03-31", "16", "Yes", "40.00"],
  ]);
  const note = "The need excludes an uncommitted facility of 25.00.";
  maturities.blocks.push({ type: "text", line: 24, end: 24, text: note });
  add("CP-3C", [
    text("Bottom line", "Funding need is near."),
    maturities,
    table(
      "Funding gap",
      ["Line", "Amount", "Drawn", "Years", "Committed", "Currency", "Scale"],
      [["Funding gap", "40.00", "—", "—", "—", "USD", "millions"]],
      40,
    ),
  ]);
  const { container } = open(snapshot, "covenant-refinancing");
  expect(screen.getByRole("cell", { name: "100.00" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Funding gap" })).toBeInTheDocument();
  expect(screen.getAllByRole("cell", { name: "40.00" })).toHaveLength(2);
  expect(screen.getByText(note)).toBeVisible();
  expect(container.textContent).not.toMatch(
    /No (?:refinancing need by maturity|funding gap) table/,
  );
  expect(
    screen.getByText("No liquidity and cash runway table is shown in this report."),
  ).toBeVisible();
});

it("names each covenant and distressed table it does not show", () => {
  const covenant = findings("covenant_refinancing");
  covenant.add("CP-3C", [text("Bottom line", "Funding need is near.")]);
  open(covenant.snapshot, "covenant-refinancing");
  for (const name of ["refinancing need by maturity", "liquidity and cash runway", "funding gap"])
    expect(screen.getByText(`No ${name} table is shown in this report.`)).toBeVisible();
  cleanup();

  const distressed = findings("distressed_restructuring");
  distressed.add("CP-2A", [text("Bottom line", "The downside case is described.")]);
  open(distressed.snapshot, "distressed-restructuring");
  for (const name of ["downside stress", "break points"])
    expect(screen.getByText(`No ${name} table is shown in this report.`)).toBeVisible();
});

it("prints downside and break-point tables whatever their columns, with no delivery-written period", () => {
  const { snapshot, add } = findings("distressed_restructuring");
  add("CP-2A", [
    text("Bottom line", "The downside case is described."),
    table("Downside stress", ["Case", "FCF (EUR m)"], [["Severe", "-120"]]),
    table("Break points", ["Condition", "EBITDA decline, %"], [["FCF reaches zero", "14.5"]], 40),
  ]);
  const { container } = open(snapshot, "distressed-restructuring");
  expect(screen.getByRole("cell", { name: "-120" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "14.5" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Downside stress" })).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/Historical|No (?:downside stress|break points) table/);
});

const CELLS_NOT_SHOWN =
  'This report does not show what the module wrote in the cells of this table that read "Withheld".';

function maturityWithSource(resources: string) {
  const { snapshot, add } = findings("covenant_refinancing");
  add("CP-3C", [
    text("Bottom line", "Funding need is near."),
    table(
      "Refinancing need by maturity",
      ["Window", "Debt maturing", "Committed resources", "Reporting unit", "Source"],
      [["Within 24 months", "646", resources, "USD million", "annual-report.pdf, pages 43–45"]],
    ),
  ]);
  return snapshot;
}

it("keeps a row's figures and unit when only its undrawn Source column holds a reference", () => {
  const { container } = open(maturityWithSource("310"), "covenant-refinancing");
  expect(screen.getByRole("cell", { name: "646" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "310" })).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/Withheld|annual-report|pages 43/);
});

it("says in words that cells are withheld when a drawn cell cannot be printed", () => {
  open(maturityWithSource("310, see facility.pdf"), "covenant-refinancing");
  expect(screen.getAllByRole("cell", { name: "Withheld" }).length).toBeGreaterThan(0);
  expect(screen.queryByRole("cell", { name: "646" })).toBeNull();
  expect(screen.getByText(CELLS_NOT_SHOWN)).toBeVisible();
});
