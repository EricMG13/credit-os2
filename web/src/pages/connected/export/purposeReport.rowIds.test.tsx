// D165: a written table in a purpose report draws no register row id. A bracket that only cites is
// left out and the figure stays; text that still cites is withheld and the report says so.
// SYNTHETIC publications; the downside cells are the reviewer's probe q6.
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { context, open, publication, table, text } from "./purposeReport.fixture";

afterEach(cleanup);

const ROW_ID = /T[0-9][A-Z]*\.\d/;
const CELLS_WITHHELD = /in the cells of this table that read .Withheld/;
// The runway table withholds under the basis sentence when its notes cannot be printed.
const NOT_SHOWN = /observation basis for this table is not shown|cells of this table that read/;
type Written = ReturnType<typeof table>;

function report(pathway: string, modules: Record<string, Written[]>) {
  const { snapshot, run, add } = publication(pathway);
  run.issuer = "Synthetic Borrower";
  for (const [module, sections] of Object.entries(modules))
    add(module, [context("Findings"), text("Bottom line", "The case is described."), ...sections]);
  return snapshot;
}

function noted(section: Written, note: string) {
  section.blocks.push({ type: "text", line: section.line + 8, end: section.line + 8, text: note });
  return section;
}

for (const heading of ["Downside stress", "Break points"])
  it(`prints no register row id from a written ${heading} table`, () => {
    const written = table(
      heading,
      ["Case", "FCF (EUR m) (T2DS.3.r09)"],
      [
        ["Severe", "-120 (T2DS.3.r01)"],
        ["Mild", "Sum of T2DS.3.r02 and T2DS.3.r03"],
      ],
    );
    const snapshot = report("distressed_restructuring", { "CP-2A": [written] });
    const { container } = open(snapshot, "distressed-restructuring");
    expect(container.textContent).not.toMatch(ROW_ID);
    expect(screen.getByRole("columnheader", { name: "FCF (EUR m)" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "-120" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Withheld" })).toBeInTheDocument();
    expect(screen.getByText(CELLS_WITHHELD)).toBeVisible();
  });

const UNIT = "Amounts are USD millions unless stated otherwise.";
const PATHS = [
  ["CP-3C", "Refinancing need by maturity"],
  ["CP-3C", "Funding gap"],
  ["CP-2D", "Liquidity and cash runway"],
  ["CP-2D", "Funding gap"],
] as const;

for (const [module, heading] of PATHS) {
  const written = () =>
    table(
      heading,
      ["Line", "Amount"],
      [
        ["Cash", "400 (T2E.5.r01)"],
        ["Gap", "T2E.5.r07 less cash"],
      ],
    );

  it(`prints no register row id from the cells of the written ${module} ${heading} table`, () => {
    const section = written();
    section.blocks.unshift({ type: "text", line: 19, end: 19, text: UNIT });
    const snapshot = report("covenant_refinancing", { [module]: [section] });
    const { container } = open(snapshot, "covenant-refinancing");
    expect(container.textContent).not.toMatch(ROW_ID);
    expect(screen.getByRole("cell", { name: "400" })).toBeInTheDocument();
    expect(screen.getByText(CELLS_WITHHELD)).toBeVisible();
  });

  it(`prints no register row id from a note of the written ${module} ${heading} table`, () => {
    const section = noted(written(), "Opening cash ties to T2E.2.r01.");
    section.blocks.unshift({ type: "text", line: 19, end: 19, text: UNIT });
    const snapshot = report("covenant_refinancing", { [module]: [section] });
    const { container } = open(snapshot, "covenant-refinancing");
    expect(container.textContent).not.toMatch(ROW_ID);
    expect(screen.queryByRole("cell", { name: "400" })).toBeNull();
    expect(screen.getByText(NOT_SHOWN)).toBeVisible();
  });
}

it("keeps a heading, cell and note that only name a module", () => {
  const written = noted(
    table(
      "Refinancing need by maturity",
      ["Facility", "Inside CP-2D horizon"],
      [["Term loan", "Not calculable: CP-2D horizon is missing"]],
    ),
    "The dates follow CP-2D.",
  );
  const snapshot = report("covenant_refinancing", { "CP-3C": [written] });
  const { container } = open(snapshot, "covenant-refinancing");
  expect(screen.getByRole("heading", { name: "Refinancing need by maturity" })).toBeVisible();
  expect(
    screen.getByRole("cell", { name: /^Not calculable: .+ horizon is missing$/ }),
  ).toBeVisible();
  expect(screen.getByText(/^The dates follow /)).toBeVisible();
  expect(container.textContent).not.toMatch(/Withheld|CP-2D/);
});
