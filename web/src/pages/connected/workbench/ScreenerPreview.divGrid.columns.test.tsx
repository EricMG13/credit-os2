import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DivGrid, GridCell, GridGroup, GridRow } from "./grid/DivGrid";
import { ScreenerLens } from "./ScreenerPreview";

afterEach(cleanup);

it("sizes each screener data column from its own content", () => {
  render(
    <ScreenerLens
      rows={[{ key: "alder", name: "Alder", runSector: "Technology", currency: "USD" }]}
      totalCount={1}
      columns={["issuer.name", "run.sector", "currency"]}
      mode="issuers"
      sort={[]}
      onModeChange={vi.fn()}
      onViewStateChange={vi.fn()}
      onIssuer={vi.fn()}
    />,
  );

  const table = screen.getByRole("table", { name: "Screener table" });
  expect(table.style.gridTemplateColumns).toBe("max-content repeat(3, minmax(max-content, auto))");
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
