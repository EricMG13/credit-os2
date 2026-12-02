import type { IssuerGroup } from "../libraryRows/group";
import { asOfDate } from "../runFigures";
import type { LibraryTableRow } from "./model";

/**
 * Adds what the search also reads: the drawn run's as-of date as written (ISO) and in the long form
 * the Library draws elsewhere, and the ticker of every run of the issuer.
 */
export function withSearchText(
  rows: readonly LibraryTableRow[],
  groupOf: ReadonlyMap<string, IssuerGroup>,
): LibraryTableRow[] {
  return rows.map((row) => {
    const tickers = (groupOf.get(row.id)?.entries ?? []).flatMap((run) =>
      run.ticker ? [run.ticker] : [],
    );
    return { ...row, searchText: [row.asOf, asOfDate(row.asOf), ...tickers] };
  });
}
