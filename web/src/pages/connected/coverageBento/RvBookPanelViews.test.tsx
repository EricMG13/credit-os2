import { readFileSync } from "node:fs";
import path from "node:path";
import { render, screen } from "@testing-library/react";
import {
  INDEX_STATISTICS_COLUMNS,
  INDEX_STATISTICS_COMPACT,
  RATING_BUCKETS,
  SECTOR_AVERAGE_COLUMNS,
  SECTOR_AVERAGES_COMPACT,
  indexStatisticsTable,
  sectorAveragesTable,
} from "./rvBookPanels";
import type {
  IndexStatisticsColumn,
  IndexStatisticsRow,
  PanelTable,
  RatingBucket,
  SectorAverageColumn,
  SectorAverageRow,
} from "./rvBookPanels";
import { IndexStatisticsPanel, SectorAveragesPanel } from "./RvBookPanelViews";

interface Schema {
  index_columns: string[];
  ratings_average_columns: string[];
  ratings_average_buckets: string[];
}
const schema = JSON.parse(
  readFileSync(
    path.resolve(
      import.meta.dirname,
      "..",
      "..",
      "..",
      "..",
      "..",
      "tests",
      "fixtures",
      "market-data",
      "schema.json",
    ),
    "utf8",
  ),
) as Schema;

describe("column constants follow the schema", () => {
  it("drop Index and Index ID, and Rating", () => {
    expect([...INDEX_STATISTICS_COLUMNS]).toEqual(schema.index_columns.slice(2));
    expect([...SECTOR_AVERAGE_COLUMNS]).toEqual(schema.ratings_average_columns.slice(1));
    expect([...RATING_BUCKETS]).toEqual(schema.ratings_average_buckets);
  });
  it("compact sets are subsets", () => {
    for (const c of INDEX_STATISTICS_COMPACT) expect(INDEX_STATISTICS_COLUMNS).toContain(c);
    for (const c of SECTOR_AVERAGES_COMPACT) expect(SECTOR_AVERAGE_COLUMNS).toContain(c);
  });
});

describe("rvBookPanels extra cases", () => {
  it("a row supplied only outside the compact set still gives a compact table", () => {
    const col: IndexStatisticsColumn = "Avg Price";
    const rows: IndexStatisticsRow[] = [{ name: "X: Ba", values: { [col]: "99.1" } }];
    const table: PanelTable | null = indexStatisticsTable(rows, "compact");
    expect(table?.head).toEqual(["Index", "Δ 1M", "YTM", "3Y DM"]);
    expect(table?.rows[0]?.cells).toEqual(["–", "–", "–"]);
    const bucket: RatingBucket = "B1";
    const only: SectorAverageColumn = "Bid";
    const sector: SectorAverageRow[] = [{ bucket, values: { [only]: "99.5" } }];
    expect(sectorAveragesTable(sector, "compact")).not.toBeNull();
  });

  it("a key left out of values draws a dash", () => {
    const table = indexStatisticsTable([{ name: "X", values: { YTM: "5.9" } }], "compact");
    expect(table?.rows[0]?.cells).toEqual(["–", "5.9", "–"]);
  });

  it("an absent bucket is not drawn", () => {
    const table = sectorAveragesTable([{ bucket: "WR", values: { "# Issuers": "1" } }], "compact");
    expect(table?.rows.map((r) => r.label)).toEqual(["WR"]);
  });

  it("a bucket outside the rating buckets throws an error naming it", () => {
    const rows = [{ bucket: "NR" as RatingBucket, values: { "# Issuers": "1" } }];
    expect(() => sectorAveragesTable(rows, "compact")).toThrow(/NR/);
  });

  it("components return null for an all-not-supplied input and draw a table otherwise", () => {
    const blank: IndexStatisticsRow[] = [{ name: "X", values: { YTM: "#N/A N/A", "3Y DM": null } }];
    const { container } = render(<IndexStatisticsPanel rows={blank} depth="detailed" />);
    expect(container).toBeEmptyDOMElement();
    render(<IndexStatisticsPanel rows={[{ name: "X", values: { YTM: "5.9" } }]} depth="compact" />);
    expect(screen.getByRole("table", { name: "Index statistics" })).toBeInTheDocument();
    render(
      <SectorAveragesPanel
        sector="Power"
        rows={[{ bucket: "B1", values: { Bid: "99.5" } }]}
        depth="compact"
      />,
    );
    expect(screen.getByRole("table", { name: "Sector averages · Power" })).toBeInTheDocument();
  });
});
