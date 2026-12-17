import { cleanup, render, screen, within } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it } from "vitest";
import { MonitorLens } from "./MonitorLens";
import { MonitorSectorChartCard } from "./MonitorSectorChartCard";
import { DEFAULT_SELECTION, ScopeBar } from "./ScopeBar";
import { ScreenerLens } from "./ScreenerLens";
import { resolveColumns, screenerCell } from "./screenerPacks";
import type { MetaPayload, QueryPayload, QueryRow, SortSpec } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  MotionGlobalConfig.skipAnimations = true;
});

it("shows loan terms in the name cell and supplied identifiers in their own columns", () => {
  const name = "Alder Fabrication Inc";
  const rows: QueryRow[] = [
    {
      key: "alder-gbp",
      issuerKey: "alder",
      name,
      currency: "GBP",
      rv: { FIGI: "BBG000ALDGBP", Bloomberg: "ALDER GBP", "Loan Name": "Alder term loan" },
    },
    {
      key: "alder-usd",
      issuerKey: "alder",
      name,
      currency: "USD",
      rv: { Bloomberg: "ALDER USD", "Loan Type": "B" },
    },
    { key: "alder-eur", issuerKey: "alder", name, currency: "EUR", assetClass: "Bond" },
  ];
  const props = {
    sort: [{ field: "issuer.name", dir: "asc" }] satisfies SortSpec[],
    columns: ["issuer.name", "rv.Bloomberg", "rv.FIGI"],
    onModeChange: () => {},
    onViewStateChange: () => {},
    onIssuer: () => {},
  };
  const view = render(<ScreenerLens {...props} mode="instruments" rows={rows} totalCount={3} />);
  const nameCells = screen
    .getAllByRole("button", { name: new RegExp(`^Open details for ${name} · `) })
    .map((button) => button.closest('[role="rowheader"]')); // D645
  expect(nameCells.map((cell) => cell?.textContent)).toEqual([
    expect.stringMatching(/^Alder Fabrication Inc\s*No report yet\s*Bond · EUR$/),
    expect.stringMatching(/^Alder Fabrication Inc\s*No report yet\s*Alder term loan · GBP$/),
    expect.stringMatching(/^Alder Fabrication Inc\s*No report yet\s*B · USD$/),
  ]);
  expect(screen.getByRole("cell", { name: "BBG000ALDGBP" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "ALDER GBP" })).toBeVisible();
  expect(screen.getByRole("cell", { name: "ALDER USD" })).toBeVisible();
  view.rerender(
    <ScreenerLens {...props} mode="issuers" rows={[{ ...rows[0], key: "alder" }]} totalCount={1} />,
  );
  expect(screen.getByRole("rowheader", { name: new RegExp(`^${name}`) })).toHaveTextContent(
    /^Alder Fabrication Inc\s*No report yet\s*$/,
  );
});

it("shows each sector's own score and sample count in Fundamental credit", () => {
  const rows: QueryRow[] = [
    { key: "a", runState: "Delivered", runSector: "Technology", factors: { Scale: 1 } },
    { key: "b", runState: "Delivered", runSector: "Technology", factors: { Scale: 2 } },
    { key: "c", runState: "Partial", runSector: "Technology", factors: { Scale: 3 } },
    { key: "d", runState: "Delivered", runSector: "Energy", factors: { Scale: 5 } },
    { key: "e", runState: "Delivered", runSector: "Energy", factors: { Scale: 5 } },
  ];
  const data: QueryPayload = {
    rows,
    totalCount: rows.length,
    portfolioSummary: null,
    signalState: "ok",
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    cohortExcluded: [],
    excludedCounts: { missing: 0, preview: 0, unverified: 0 },
  };
  render(
    <MonitorLens
      data={data}
      showRec={false}
      canStart={false}
      heatmapRows={rows}
      activeCell={null}
      onSelectCell={() => {}}
    >
      {null}
    </MonitorLens>,
  );
  const card = within(screen.getByRole("region", { name: "Fundamental credit" }));
  expect(card.getByText("n = 3")).toBeVisible();
  expect(card.getByText("n = 2")).toBeVisible();
  const values = card.getAllByText("Scale").map((label) => label.closest("li")?.textContent);
  expect(values).toEqual(expect.arrayContaining(["Scale2.00", "Scale–"]));
});

it("excludes an unstated reporting grain from the latest leverage median", () => {
  const rows: QueryRow[] = [2, 4, 6, 100].map((value) => ({
    key: String(value),
    currency: "USD",
    runState: "Delivered",
    runSector: "Technology",
    cp1: {
      ratio: {
        net_debt_to_ebitda: {
          value: String(value),
          metric: "net_debt_to_ebitda",
          period_label: "FY2025",
          origin: "stated",
          note: null,
          gap_reason: null,
          unit: "x",
          cohort_key: ["FY", "2025-Q4", "consolidated", "multiple", value === 100 ? null : "USD"],
        },
      },
    },
  }));
  render(
    <MonitorSectorChartCard
      rows={rows}
      periodKey={null}
      rvLoaded={false}
      expanded={false}
      onToggleExpand={() => {}}
    />,
  );
  const sector = screen.getByText("Technology").closest("li");
  expect(sector).toHaveTextContent(/4\.00x.*n = 3/);
  expect(sector).not.toHaveTextContent(/computed/i);
});

it("keeps a plain workbook Size on its written scale in the Screener", () => {
  const row: QueryRow = {
    key: "a",
    currency: "USD",
    size_currency: "USD",
    rv: { Size: "250000000" },
  };
  const [column] = resolveColumns(["rv.Size"], "market_rv", "instruments");
  if (!column) throw new Error("Size column is unavailable");
  expect(screenerCell(row, column, null).text).toBe("250,000,000");
});

it("keeps the active Coverage lens marker opaque at mount and lens buttons visible in forced colors", () => {
  MotionGlobalConfig.skipAnimations = false;
  const meta: MetaPayload = {
    totalCount: 0,
    rvLoaded: false,
    taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
    runSectors: [],
    runStates: [],
    pathways: [],
    currencies: [],
    instrumentCurrencies: [],
    ratingBuckets: [],
    portfolios: [],
    recReferences: [],
    watchlists: [],
    periods: [],
    signalState: "ok",
  };
  render(<ScopeBar meta={meta} selection={DEFAULT_SELECTION} onChange={() => {}} />);
  const nav = screen.getByRole("navigation", { name: "Coverage lenses" });
  const marker = nav.querySelector<HTMLElement>("[data-motion]");
  expect(marker?.style.opacity).toBe("1");
  for (const button of within(nav).getAllByRole("button")) {
    expect(button.className).toContain("forced-colors:border-[Canvas]");
  }
});
