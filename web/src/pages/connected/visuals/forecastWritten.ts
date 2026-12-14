import { displayNumber } from "@/utils/displayNumber";
import { parsePeriod } from "@/utils/periodOrder";
import { latestReported, periodPlace } from "../reportView";
import { gridOf, type Grid } from "./legacyForecastGrid";
import { record, word } from "./visualData";

type Column = Grid["columns"][number];
type Row = Grid["rows"][number];

export const forecastCoordinate = ({ label, group, start, end }: Column) =>
  JSON.stringify([group, label, start, end]);

export function writtenForecastOf(raw: unknown) {
  const data = record(raw);
  const grid = gridOf(data);
  const unit = word(data.units);
  if (!grid || !unit) return null;
  // The publisher reserves the main calculated downside caption for the stress case,
  // or for the drivers-only case if stress is unavailable. The written grid keeps the full name.
  const mainDownside = grid.columns.some(({ caseKey }) => caseKey === "DOWNSIDE")
    ? "DOWNSIDE"
    : "DOWNSIDE_DRIVERS";
  const columns = grid.columns.map((column) =>
    column.caseKey === mainDownside && column.group !== "Downside case"
      ? { ...column, writtenGroup: column.group, group: "Downside case" }
      : column,
  );
  const ids = grid.rows.map(({ id }) => id);
  const coordinates = columns.map(forecastCoordinate);
  if (ids.some((id) => !id) || new Set(ids).size !== ids.length) return null;
  if (new Set(coordinates).size !== coordinates.length) return null;
  return { ...grid, columns, unit };
}

/** Only rows with the same stated definition may share the earlier reported column. */
const comparableActuals: Readonly<Record<string, string>> = {
  revenue: "Revenue",
  gross_profit: "Gross profit",
  closing_cash: "Closing cash",
};

export function writtenHistory(main: Grid) {
  const candidates = main.columns
    .map((column, index) => ({ column, index }))
    .filter(({ column }) => {
      const parsed = parsePeriod(column.label);
      return parsed?.periodClass === "ltm" && !parsed.priorLtm;
    });
  return latestReported(candidates, ({ column }) => periodPlace(column.label))?.latest;
}

export function actualForWritten(
  main: Grid,
  id: string,
  history: ReturnType<typeof writtenHistory>,
) {
  if (!history || !Object.hasOwn(comparableActuals, id)) return undefined;
  const rows = main.rows.filter(
    ({ label, kind }) => label === comparableActuals[id] && kind === "money",
  );
  return rows.length === 1 ? rows[0]?.cells[history.index] : undefined;
}

const ACTUAL_GAP = {
  status: "na",
  display: displayNumber(null),
  reason: "No comparable last-twelve-month figure is published for this line.",
};

const COORDINATE_GAP = {
  status: "na",
  display: displayNumber(null),
  reason: "The calculated model supplies no unique ratio for this case and recorded date span.",
};

/** Use the authored operating lines and join each calculated credit ratio by case and exact period. */
export function lenderGridOf(
  written: NonNullable<ReturnType<typeof writtenForecastOf>>,
  main: Grid,
  other: Grid | null,
  reportingUnit: string,
): Grid {
  const history = writtenHistory(main);
  const columns = history ? [history.column, ...written.columns] : written.columns;
  const authored = written.rows.map((row): Row => {
    const actual = actualForWritten(main, row.id ?? "", history);
    return {
      ...row,
      writtenUnit: written.unit,
      cells: history
        ? [actual ? { ...actual, reportingUnit } : ACTUAL_GAP, ...row.cells]
        : row.cells,
    };
  });
  const modelGrids = other ? [main, other] : [main];
  const positions = new Map<string, { grid: Grid; index: number }[]>();
  for (const grid of modelGrids)
    grid.columns.forEach((column, index) => {
      const key = forecastCoordinate(column);
      const matches = positions.get(key) ?? [];
      matches.push({ grid, index });
      positions.set(key, matches);
    });

  const ratios = main.rows
    .filter(({ band }) => band === "Credit metrics" || band === "Credit stats")
    .map((row): Row => ({
      ...row,
      cells: columns.map((column) => {
        const matches = positions.get(forecastCoordinate(column));
        const match = matches?.length === 1 ? matches[0] : undefined;
        if (!match) return COORDINATE_GAP;
        const rows = match.grid.rows.filter(
          (candidate) =>
            candidate.band === row.band &&
            candidate.label === row.label &&
            candidate.kind === row.kind,
        );
        return (rows.length === 1 ? rows[0]?.cells[match.index] : undefined) ?? COORDINATE_GAP;
      }),
    }));
  return { columns, rows: [...authored, ...ratios] };
}
