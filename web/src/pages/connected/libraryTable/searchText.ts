import type { IssuerGroup } from "../libraryRows/group";
import { asOfDate } from "../runFigures";
import type { LibraryTableRow } from "./model";

/**
 * Adds the selected and latest run dates in ISO and long form, and the ticker and catalogue
 * issuer id of every run of the issuer.
 */
export function withSearchText(
  rows: readonly LibraryTableRow[],
  groupOf: ReadonlyMap<string, IssuerGroup>,
): LibraryTableRow[] {
  return rows.map((row) => {
    const tickers = (groupOf.get(row.id)?.entries ?? []).flatMap((run) =>
      run.ticker ? [run.ticker] : [],
    );
    const ids = (groupOf.get(row.id)?.entries ?? []).map((run) => run.issuer);
    const latest = row.latestRun;
    const latestDates = latest ? [latest.asOf, asOfDate(latest.asOf)] : [];
    return {
      ...row,
      searchText: [row.asOf, asOfDate(row.asOf), ...latestDates, ...tickers, ...ids],
    };
  });
}
