import type { ReactElement } from "react";
import { ChartTable } from "@/components/chart/ChartTable";
import {
  indexStatisticsTable,
  sectorAveragesTable,
  type IndexStatisticsRow,
  type SectorAverageRow,
} from "./rvBookPanels";

export function IndexStatisticsPanel(props: {
  rows: readonly IndexStatisticsRow[];
  depth: "compact" | "detailed";
}): ReactElement | null {
  const table = indexStatisticsTable(props.rows, props.depth);
  if (table === null) return null;
  return <ChartTable caption="Index statistics" head={table.head} rows={table.rows} />;
}

export function SectorAveragesPanel(props: {
  sector: string;
  rows: readonly SectorAverageRow[];
  depth: "compact" | "detailed";
}): ReactElement | null {
  const table = sectorAveragesTable(props.rows, props.depth);
  if (table === null) return null;
  return (
    <ChartTable caption={`Sector averages · ${props.sector}`} head={table.head} rows={table.rows} />
  );
}
