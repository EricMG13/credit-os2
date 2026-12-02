import { factsOf, latestRun } from "../coverageData";
import {
  cellOf,
  dataFields,
  instrumentsOf,
  marketText,
  MEASURES,
  threeYear,
  type Reply,
  type Row,
} from "./model";

/**
 * The empty rule's readers (plan 3.4): a side card is drawn only where its body has something to
 * draw. They read the reply as written and compute nothing.
 */

/** Scatter: some row has a numeric Coverage data figure, and some row has a 3-to-5-year instrument with a DM, spread or yield figure. */
export function scatterHasFigures(data: Reply, rows: readonly Row[]): boolean {
  const fields = dataFields(data).filter((field) => field.kind === "number");
  const figure = rows.some((row) =>
    fields.some((field) => cellOf(row, field.id, field.label)?.value != null),
  );
  if (!figure) return false;
  return rows.some((row) => {
    const held = threeYear(instrumentsOf(data.market, row.issuer.key));
    return held !== null && MEASURES.some(({ id }) => marketText(held[id], id) !== null);
  });
}

/** Trend: some row's newest run has a written (non-gap) figure for a numeric field. */
export function trendHasFigures(data: Reply, rows: readonly Row[]): boolean {
  const fields = dataFields(data).filter((field) => field.kind === "number");
  return rows.some((row) => {
    const run = latestRun(row.issuer);
    return (
      run !== undefined &&
      fields.some((field) =>
        factsOf(data, run.key, field.id).some((fact) => !fact.gap && fact.at !== null),
      )
    );
  });
}
