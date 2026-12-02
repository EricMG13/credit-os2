import { runPathway } from "../publishedReport";
import type { IssuerGroup } from "../libraryRows/group";
import { asOfDate } from "../runFigures";

/** The accessible name of Open: the issuer, and the run it opens when that is not the one the row draws. */
export function openName(issuer: string, group: IssuerGroup): string {
  const linked = group.linked;
  if (!linked || linked.id === group.newest.id) return `Open ${issuer}`;
  const pathway = runPathway(group.runsById.get(linked.id) ?? { pathway: null }, linked);
  return `Open ${issuer}, ${pathway}, ${asOfDate(linked.date)}`;
}
