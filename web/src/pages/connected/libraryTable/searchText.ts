import type { IssuerGroup } from "../libraryRows/group";
import type { LibraryTableRow } from "./model";

/**
 * Adds the ticker and catalogue issuer id of every run of the issuer; per-run dates are checked
 * per run in `model.ts` so search terms do not cross-match across two runs.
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
    return {
      ...row,
      searchText: [...tickers, ...ids],
    };
  });
}
