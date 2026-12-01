import { render, screen, within } from "@testing-library/react";
import {
  INDEX_STATISTICS_COLUMNS,
  RATING_BUCKETS,
  SECTOR_AVERAGE_COLUMNS,
  indexStatisticsTable,
  sectorAveragesTable,
} from "./rvBookPanels";
import type {
  IndexStatisticsRow,
  RatingBucket,
  SectorAverageColumn,
  SectorAverageRow,
} from "./rvBookPanels";
import { IndexStatisticsPanel, SectorAveragesPanel } from "./RvBookPanelViews";
import type { RvCell } from "./rvCell";

// The literal values of tests/fixtures/market-data/index-statistics.csv (the Index ID column is
// the identifier, listed first here as it is in the file).
const INDEX_FIXTURE: { label: string; id: string; cells: string[] }[] = [
  {
    label: "Synthetic Leveraged Loan Index: Ba",
    id: "SYNIDX01",
    cells: [
      "342.7",
      "99.17",
      "-0.0625",
      "0.0625",
      "-0.1875",
      "-0.3125",
      "-0.3125",
      "-0.25",
      "0.9375",
      "5.9",
      "240",
    ],
  },
  {
    label: "Synthetic Leveraged Loan Index: Ba/B",
    id: "SYNIDX02",
    cells: [
      "1309.2",
      "97.10",
      "0",
      "-0.125",
      "-0.1875",
      "0.25",
      "-0.5",
      "0.1875",
      "-0.6875",
      "7.4",
      "407",
    ],
  },
  {
    label: "Synthetic Leveraged Loan Index: B",
    id: "SYNIDX03",
    cells: [
      "987.9",
      "96.05",
      "0",
      "-0.125",
      "0.1875",
      "-0.0625",
      "-0.5",
      "-0.1875",
      "0.1875",
      "8.0",
      "470",
    ],
  },
  {
    label: "Synthetic Leveraged Loan Index: Caa",
    id: "SYNIDX04",
    cells: [
      "89.2",
      "76.44",
      "0",
      "-0.375",
      "0.5625",
      "-0.9375",
      "-1.125",
      "3",
      "-2.1875",
      "18.3",
      "1527",
    ],
  },
];

// The literal values of tests/fixtures/market-data/telecoms-ratings-average.csv.
const SECTOR_FIXTURE: Record<RatingBucket, string[]> = {
  Ba2: [
    "1",
    "1870",
    "182.5",
    "08-Jul-28",
    "99.13",
    "99.38",
    "0",
    "0.13",
    "-0.31",
    "-0.06",
    "-0.81",
    "-1.88",
    "1.75",
    "6.1",
    "209",
  ],
  Ba3: [
    "3",
    "4468.33",
    "233.33",
    "05-Aug-30",
    "99.42",
    "100.17",
    "0.08",
    "0.16",
    "0.28",
    "0.08",
    "-0.21",
    "0.21",
    "0.52",
    "6.3",
    "240.67",
  ],
  B1: [
    "6",
    "1806.67",
    "275",
    "08-Jun-31",
    "99.58",
    "100.13",
    "0.03",
    "-0.01",
    "0.09",
    "-0.23",
    "0.1",
    "0.49",
    "0.5",
    "6.72",
    "284",
  ],
  B2: [
    "11",
    "3529",
    "325.68",
    "20-Dec-30",
    "99.5",
    "100.06",
    "0",
    "-0.01",
    "0.17",
    "0.19",
    "-0.31",
    "-0.06",
    "0.25",
    "7.2",
    "332.73",
  ],
  B3: [
    "10",
    "2672.3",
    "397.5",
    "14-Feb-30",
    "97.76",
    "98.25",
    "-0.01",
    "-0.08",
    "0.24",
    "0.42",
    "-0.11",
    "0.98",
    "-0.54",
    "8.54",
    "480.3",
  ],
  Caa1: [
    "2",
    "4845",
    "487.5",
    "26-Feb-33",
    "75.69",
    "77.25",
    "0",
    "0.09",
    "-0.97",
    "2.19",
    "0.44",
    "0.34",
    "-0.63",
    "12.3",
    "1464",
  ],
  Caa2: [
    "3",
    "3796.67",
    "633.33",
    "11-Aug-29",
    "81.46",
    "83.04",
    "-0.29",
    "0.31",
    "0",
    "2.08",
    "0.44",
    "-0.17",
    "2.88",
    "16.17",
    "1372.33",
  ],
  Caa3: ["0", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-"],
  WR: [
    "1",
    "2875",
    "325",
    "22-Jul-30",
    "99.5",
    "99.88",
    "-0.13",
    "0.19",
    "-0.19",
    "0.13",
    "0",
    "1.69",
    "-1.13",
    "7.3",
    "335",
  ],
};

function indexRows(): IndexStatisticsRow[] {
  return INDEX_FIXTURE.map(({ label, cells }) => ({
    name: label,
    values: Object.fromEntries(INDEX_STATISTICS_COLUMNS.map((c, i) => [c, cells[i]])),
  }));
}

function sectorRow(
  bucket: RatingBucket,
  overrides: Partial<Record<SectorAverageColumn, RvCell>> = {},
): SectorAverageRow {
  const cells = SECTOR_FIXTURE[bucket];
  const values: Partial<Record<SectorAverageColumn, RvCell>> = Object.fromEntries(
    SECTOR_AVERAGE_COLUMNS.map((c, i) => [c, cells[i]]),
  );
  return { bucket, values: { ...values, ...overrides } };
}

function sectorRows(
  overridesFor: Partial<Record<RatingBucket, Partial<Record<SectorAverageColumn, RvCell>>>> = {},
) {
  return RATING_BUCKETS.map((bucket) => sectorRow(bucket, overridesFor[bucket]));
}

const SHUFFLED: RatingBucket[] = ["B3", "WR", "Ba2", "Caa2", "B1", "Caa3", "Ba3", "Caa1", "B2"];

function sectorCell(
  table: NonNullable<ReturnType<typeof sectorAveragesTable>>,
  bucket: string,
  column: string,
) {
  const row = table.rows.find((r) => r.label === bucket);
  expect(row).toBeDefined();
  const at = table.head.indexOf(column);
  expect(at).toBeGreaterThan(0);
  return row?.cells[at - 1];
}

describe("rvBookPanels answer key", () => {
  it("1. index table, detailed: head, four rows in order, no identifier", () => {
    const table = indexStatisticsTable(indexRows(), "detailed");
    expect(table).not.toBeNull();
    expect(table?.head).toEqual(["Index", ...INDEX_STATISTICS_COLUMNS]);
    const labels = table?.rows.map((r) => r.label) ?? [];
    expect(labels).toHaveLength(4);
    expect(labels.map((l) => l.split(": ").pop())).toEqual(["Ba", "Ba/B", "B", "Caa"]);
    const everything = [...(table?.head ?? []), ...(table?.rows.flatMap((r) => r.cells) ?? [])];
    expect(everything).not.toContain("SYNIDX01");
    expect(everything).not.toContain("Index ID");
  });

  it("2. index table, compact: three columns and the Ba row's cells", () => {
    const table = indexStatisticsTable(indexRows(), "compact");
    expect(table?.head).toEqual(["Index", "Δ 1M", "YTM", "3Y DM"]);
    const ba = table?.rows.find((r) => r.label.endsWith(": Ba"));
    expect(ba?.cells).toEqual(["(0.1875)", "5.9", "240"]);
  });

  it("3. sector table, detailed: head and rating order whatever the input order", () => {
    const table = sectorAveragesTable(
      SHUFFLED.map((b) => sectorRow(b)),
      "detailed",
    );
    expect(table?.head).toEqual(["Rating", ...SECTOR_AVERAGE_COLUMNS]);
    expect(table?.rows.map((r) => r.label)).toEqual([
      "Ba2",
      "Ba3",
      "B1",
      "B2",
      "B3",
      "Caa1",
      "Caa2",
      "Caa3",
      "WR",
    ]);
  });

  it("4. a cell not supplied draws a dash, never zero; a real zero draws 0", () => {
    const rows = sectorRows({
      Ba2: { Bid: "#N/A N/A", Ask: null },
    });
    const withoutKey = rows.map((r) => {
      if (r.bucket !== "Ba3") return r;
      const values = { ...r.values };
      delete values["Mid YTM"];
      return { ...r, values };
    });
    const table = sectorAveragesTable(withoutKey, "detailed");
    expect(table).not.toBeNull();
    if (!table) return;
    expect(sectorCell(table, "Ba2", "Bid")).toBe("–");
    expect(sectorCell(table, "Ba2", "Ask")).toBe("–");
    expect(sectorCell(table, "Ba3", "Mid YTM")).toBe("–");
    expect(sectorCell(table, "Caa3", "# Issuers")).toBe("0");
    for (const column of SECTOR_AVERAGE_COLUMNS.filter((c) => c !== "# Issuers")) {
      expect(sectorCell(table, "Caa3", column)).toBe("–");
    }
  });

  it("5. sector table, compact: three columns", () => {
    const table = sectorAveragesTable(sectorRows(), "compact");
    expect(table?.head).toEqual(["Rating", "# Issuers", "Mid YTM", "Mid 3Y DM"]);
  });

  it("6. no rows, or no supplied cell anywhere, draws no table and no panel", () => {
    expect(indexStatisticsTable([], "compact")).toBeNull();
    expect(sectorAveragesTable([], "compact")).toBeNull();
    const { container } = render(<IndexStatisticsPanel rows={[]} depth="compact" />);
    expect(container).toBeEmptyDOMElement();

    const values = Object.fromEntries(
      SECTOR_AVERAGE_COLUMNS.map((c, i): [SectorAverageColumn, RvCell] => [
        c,
        i % 2 === 0 ? "-" : "#N/A N/A",
      ]),
    );
    const empty: SectorAverageRow[] = [{ bucket: "Caa3", values }];
    expect(sectorAveragesTable(empty, "compact")).toBeNull();
    expect(sectorAveragesTable(empty, "detailed")).toBeNull();
    const sector = render(<SectorAveragesPanel sector="Telecoms" rows={empty} depth="compact" />);
    expect(sector.container).toBeEmptyDOMElement();
  });

  it("6a. index table, detailed: the Ba/B market value is grouped", () => {
    const table = indexStatisticsTable(indexRows(), "detailed");
    const at = table?.head.indexOf("Market Value ($Bn)") ?? -1;
    expect(at).toBeGreaterThan(0);
    const row = table?.rows.find((r) => r.label.endsWith(": Ba/B"));
    expect(row?.cells[at - 1]).toBe("1,309.2");
  });

  it("7. the rendered sector panel is a named table; a not-supplied cell reads as a dash", () => {
    render(
      <SectorAveragesPanel
        sector="Telecoms"
        rows={sectorRows({ Ba2: { "Mid 3Y DM": "#N/A N/A" } })}
        depth="detailed"
      />,
    );
    const table = screen.getByRole("table", { name: "Sector averages · Telecoms" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(10);
    const headers = within(table)
      .getAllByRole("columnheader")
      .map((h) => h.textContent);
    const at = headers.indexOf("Mid 3Y DM");
    expect(at).toBeGreaterThan(0);
    const ba2 = rows.find((r) => within(r).queryByRole("rowheader", { name: "Ba2" }) !== null);
    expect(ba2).toBeDefined();
    if (!ba2) return;
    const cells = within(ba2).getAllByRole("cell");
    expect(cells[at - 1]).toHaveTextContent(/^–$/);
    expect(within(table).queryByText("n.a.")).not.toBeInTheDocument();
  });

  it("8. a duplicate bucket throws an error naming it", () => {
    const rows = [sectorRow("B2"), sectorRow("B3"), sectorRow("B2")];
    expect(() => sectorAveragesTable(rows, "detailed")).toThrow(/B2/);
  });
});
