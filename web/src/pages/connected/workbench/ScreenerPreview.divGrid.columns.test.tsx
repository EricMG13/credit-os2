import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DivGrid, GridCell, GridGroup, GridRow } from "./grid/DivGrid";
import { ScreenerLens } from "./ScreenerPreview";

afterEach(cleanup);

function drawSingleIssuer(selectedIssuer?: string) {
  render(
    <ScreenerLens
      rows={[{ key: "alder", name: "Alder", runSector: "Technology", currency: "USD" }]}
      totalCount={1}
      columns={["issuer.name", "run.sector", "currency"]}
      mode="issuers"
      sort={[]}
      selectedIssuer={selectedIssuer}
      onModeChange={vi.fn()}
      onViewStateChange={vi.fn()}
      onIssuer={vi.fn()}
    />,
  );
}

it("sizes each screener data column from its own content", () => {
  drawSingleIssuer();
  const table = screen.getByRole("table", { name: "Screener table" });
  expect(table.style.gridTemplateColumns).toBe("max-content repeat(3, minmax(max-content, auto))");
});

function readCoverageRules() {
  const css = readFileSync(
    new NodeURL("../../../styles/clean-sheet-coverage.css", import.meta.url),
    "utf8",
  ).replace(/\/\*[\s\S]*?\*\//g, "");
  const groups: string[] = [];
  const rules = [];
  // Match leaf rules whole and track the braces of enclosing layers and media queries.
  for (const [, selector, declarations, group] of css.matchAll(
    /([^{}]+)\{([^{}]*)\}|([^{}]+)\{|}/g,
  )) {
    if (selector !== undefined && declarations !== undefined) {
      rules.push({ selector: selector.trim(), declarations, scope: groups.join(" > ") });
    } else if (group !== undefined) {
      groups.push(group.trim());
    } else {
      groups.pop();
    }
  }
  return rules;
}

it("draws the single-issuer header seam on the sampled header cell in print and forced colors", () => {
  drawSingleIssuer("alder");
  const headerCell = screen.getByRole("columnheader", { name: "Issuer" });
  const headerRow = headerCell.closest('[role="row"]');
  const headGroup = headerRow?.closest('[role="rowgroup"]');
  const selectedRow = screen.getByRole("row", { name: /Alder/ });
  expect(headerRow).toBeInTheDocument();
  expect(headGroup).toBeInTheDocument();
  expect(selectedRow).toHaveAttribute("aria-current", "true");
  expect(selectedRow.matches('.cs-cov-div-grid-body > [role="row"]:first-child')).toBe(true);

  const rules = readCoverageRules();
  const componentRules = rules.filter(({ scope }) => scope === "@layer components");
  const contrastRules = rules.filter(
    ({ scope }) => scope === "@layer components > @media print, (forced-colors: active)",
  );
  const bottomBorder = /@apply\s+[^;]*\bborder-b(?=\s|;)/;
  const zeroBottomBorder =
    /\bborder-(?:bottom-)?width:\s*0(?:px)?\s*;|@apply\s+[^;]*\bborder-(?:b-)?0(?=\s|;)/;
  const drawsBottomBorder = (element: Element | null | undefined) =>
    componentRules.some(
      ({ selector, declarations }) => element?.matches(selector) && bottomBorder.test(declarations),
    );

  expect(
    componentRules.some(
      ({ selector, declarations }) =>
        selectedRow.matches(selector) && /\bborder-top-width:\s*0(?:px)?\s*;/.test(declarations),
    ),
  ).toBe(true);
  expect.soft(drawsBottomBorder(headGroup), "the rowgroup should not own the seam").toBe(false);
  expect
    .soft(drawsBottomBorder(headerRow), "the header row should not double the seam")
    .toBe(false);
  expect
    .soft(drawsBottomBorder(headerCell), "the sampled header cell should own the seam")
    .toBe(true);
  expect(
    componentRules.some(
      ({ selector, declarations }) =>
        headerCell.matches(selector) && zeroBottomBorder.test(declarations),
    ),
  ).toBe(false);
  expect(
    contrastRules.some(
      ({ selector, declarations }) =>
        headerCell.matches(selector) && /\bborder-color:\s*CanvasText\s*;/.test(declarations),
    ),
  ).toBe(true);
});

it.each([
  ["table", <DivGrid columns="auto" role={undefined} />],
  ["rowgroup", <GridGroup role={undefined} />],
  ["row", <GridRow role={undefined} />],
  ["cell", <GridCell role={undefined} />],
])("preserves the default %s role when role is undefined", (role, element) => {
  render(element);
  expect(screen.getByRole(role)).toBeInTheDocument();
});

it("honors explicit grid and cell roles", () => {
  render(
    <DivGrid columns="auto" role="grid">
      <GridRow>
        <GridCell role="columnheader">Issuer</GridCell>
      </GridRow>
      <GridRow>
        <GridCell role="gridcell">Alder</GridCell>
      </GridRow>
    </DivGrid>,
  );

  expect(screen.getByRole("grid")).toBeInTheDocument();
  expect(screen.getByRole("columnheader", { name: "Issuer" })).toBeInTheDocument();
  expect(screen.getByRole("gridcell", { name: "Alder" })).toBeInTheDocument();
});

it("uses minHeight on Screener body rows so wrapped rating.rank badges cannot overflow", () => {
  render(
    <ScreenerLens
      rows={[
        {
          key: "alder",
          name: "Alder",
          ratings: [
            { agency: "S&P", symbol: "BB-", watch: null, date: null },
            { agency: "Moody's", symbol: "Ba3", watch: null, date: null },
          ],
        },
      ]}
      totalCount={1}
      columns={["issuer.name", "rating.rank"]}
      mode="issuers"
      sort={[]}
      onModeChange={vi.fn()}
      onViewStateChange={vi.fn()}
      onIssuer={vi.fn()}
    />,
  );
  const bodyRow = screen.getByRole("row", { name: /Alder/ });
  expect(bodyRow.style.minHeight).toBe("46px");
  expect(bodyRow.style.height).toBe("");
});

it("applies cs-cov-div-grid body, scroll-margin, and print rules to role=gridcell", () => {
  render(
    <DivGrid className="cs-cov-div-grid" columns="auto" role="grid">
      <GridGroup className="cs-cov-div-grid-body">
        <GridRow>
          <GridCell role="gridcell" className="bg-pastel-green-fill">
            Alder
          </GridCell>
        </GridRow>
      </GridGroup>
    </DivGrid>,
  );
  const gridcell = screen.getByRole("gridcell", { name: "Alder" });
  const rules = readCoverageRules();
  const componentRules = rules.filter(({ scope }) => scope === "@layer components");
  const printRules = rules.filter(({ scope }) => scope === "@layer components > @media print");

  expect(
    componentRules.some(
      ({ selector, declarations }) =>
        gridcell.matches(selector) &&
        /scroll-margin-top:\s*calc\(var\(--cs-topbar-h\)\s*\+\s*var\(--cs-row-h\)\)/.test(
          declarations,
        ),
    ),
  ).toBe(true);
  expect(
    componentRules.some(
      ({ selector, declarations }) =>
        gridcell.matches(selector) &&
        /whitespace-nowrap/.test(declarations) &&
        /tabular-nums/.test(declarations),
    ),
  ).toBe(true);
  expect(
    printRules.some(
      ({ selector, declarations }) =>
        gridcell.matches(selector) && /print-color-adjust:\s*exact/.test(declarations),
    ),
  ).toBe(true);
});
