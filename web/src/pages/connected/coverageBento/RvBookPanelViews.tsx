import type { ReactElement } from "react";
import { DataTable, type DataTableColumn } from "@/components/application/table/data-table";
import { SelectMenu } from "@/components/base/select/select-menu";
import { StaleMark } from "@/components/gap/StaleMark";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { readTimeText, type RvBlock } from "../coverage/rvReply";
import { FigureSources } from "../coverage/FigureSources";
import {
  INDEX_STATISTICS_SCHEMA,
  SECTOR_AVERAGES_SCHEMA,
  blockTables,
  rvBookNotes,
  shownBlockId,
  type BlockTable,
  type RvDepth,
} from "./rvBookPanels";

const INDEX_TITLE = "Index statistics";
const SECTOR_TITLE = "Sector averages";

type TableRow = BlockTable["rows"][number];

function BlockGrid({ label, table }: { label: string; table: BlockTable }): ReactElement | null {
  const [first = "", ...rest] = table.head;
  const columns: DataTableColumn<TableRow>[] = [
    { key: "label", header: first, pinned: true, cell: (row) => row.label },
    ...rest.map((header, at) => ({
      key: `c${String(at)}`,
      header,
      numeric: true,
      cell: (row: TableRow) => row.cells[at],
    })),
  ];
  return (
    <DataTable
      label={label}
      columns={columns}
      rows={table.rows}
      rowId={(row) => row.id}
      rowHeight={32}
    />
  );
}

/** The card's one stale mark (the file's) and its one trace button; the tables carry neither. */
function CardBar({
  title,
  tables,
  readAt,
  children,
}: {
  title: string;
  tables: readonly BlockTable[];
  readAt: string | null;
  children?: ReactElement;
}): ReactElement {
  const readText = readAt === null ? null : readTimeText(readAt, new Date());
  const trace = { ...localTrace(title, rvBookNotes(tables, readText)) };
  return (
    <div className="flex items-end gap-2">
      {children}
      <div className="ml-auto flex items-center gap-2">
        {tables.some((table) => table.stale) && <StaleMark />}
        <FigureSources trace={trace} />
      </div>
    </div>
  );
}

export function IndexStatisticsPanel({
  blocks,
  depth,
  readAt = null,
}: {
  blocks: readonly RvBlock[];
  depth: RvDepth;
  /** The RV book's read time as the reply wrote it, for the drawer. */
  readAt?: string | null;
}): ReactElement | null {
  const tables = blockTables(blocks, INDEX_STATISTICS_SCHEMA, depth);
  if (tables.length === 0) return null;
  return (
    <div className="flex flex-col gap-3">
      <CardBar title={INDEX_TITLE} tables={tables} readAt={readAt} />
      {tables.map((table) => (
        <BlockGrid key={table.id} label={INDEX_TITLE} table={table} />
      ))}
    </div>
  );
}

export function SectorAveragesPanel({
  blocks,
  chosen,
  onChoose,
  depth,
  readAt = null,
}: {
  blocks: readonly RvBlock[];
  /** The block id the page has settled on (the reader's pick, else the issuer's block); null means the first. */
  chosen: string | null;
  onChoose: (id: string) => void;
  depth: RvDepth;
  readAt?: string | null;
}): ReactElement | null {
  const tables = blockTables(blocks, SECTOR_AVERAGES_SCHEMA, depth);
  const shownId = shownBlockId(
    tables.map((table) => table.id),
    chosen,
  );
  const shown = tables.find((table) => table.id === shownId);
  if (shown === undefined) return null;
  const options = tables.map((table) => ({
    value: table.id,
    label: blocks.find((block) => block.id === table.id)?.title ?? table.id,
  }));
  return (
    <div className="flex flex-col gap-3">
      <CardBar title={SECTOR_TITLE} tables={[shown]} readAt={readAt}>
        <SelectMenu
          label="Sector averages for"
          options={options}
          value={shown.id}
          onChange={onChoose}
        />
      </CardBar>
      <BlockGrid label={SECTOR_TITLE} table={shown} />
    </div>
  );
}
