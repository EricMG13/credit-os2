import type { LibraryIndex } from "../publishedReport";
import { shortAsOfDate } from "../runFigures";
import { comparePublishedAt, type IssuerGroup } from "./group";
import type { NextEventState } from "./nextEvent";

/** What Signal says about one issuer's news: only the fields a shelf row reads. */
type ShelfNews = {
  count7d: number;
  flag: string | null;
  latest: { headline: string; date: string } | null;
};

/** The Library reply with the news the service carried; absent where Signal holds no store. */
export type ShelfIndex = LibraryIndex & { news?: Record<string, ShelfNews> };

export type SortBy = "issuer" | "updated" | "next";
export type GroupBy = "none" | "sector" | "pathway";
export const SORTS: readonly { value: SortBy; label: string }[] = [
  { value: "issuer", label: "Issuer" },
  { value: "updated", label: "Last updated" },
  { value: "next", label: "Next event" },
];
export const GROUPS: readonly { value: GroupBy; label: string }[] = [
  { value: "none", label: "None" },
  { value: "sector", label: "Sector" },
  { value: "pathway", label: "Pathway" },
];

/** The issuer's Library key, as the service keys its news and Coverage: the issuer key, else the folder. */
const libraryKeyOf = (group: IssuerGroup) => group.key.replace(/^(?:issuer|folder):/, "");

/** The row's "View in Coverage" address, with the issuer selected (R16 reads `issuer`). */
export const coverageHref = (group: IssuerGroup) =>
  `/coverage?issuer=${encodeURIComponent(libraryKeyOf(group))}`;

/**
 * The issuer's news count in the last seven days: the service's count where Signal links the issuer,
 * undefined (no count drawn, never 0) where it does not, or where the reply carried no news at all.
 */
export function newsCount(group: IssuerGroup, news: ShelfIndex["news"]): number | undefined {
  const key = libraryKeyOf(group);
  if (!news || !Object.hasOwn(news, key)) return undefined;
  const count = news[key]?.count7d;
  return typeof count === "number" && Number.isInteger(count) && count >= 0 ? count : undefined;
}

/** The newest publication time among the issuer's runs, for "last updated"; "" when none is published. */
function updatedAt(group: IssuerGroup): string {
  let latest: string | undefined;
  for (const run of group.runsById.values()) {
    if (run.publicationVerified !== true || !run.publishedAt) continue;
    if (latest === undefined || comparePublishedAt(run.publishedAt, latest) > 0)
      latest = run.publishedAt;
  }
  return latest ?? "";
}

const byName = (a: IssuerGroup, b: IssuerGroup) =>
  a.standing.name.localeCompare(b.standing.name) || a.key.localeCompare(b.key);

/**
 * The groups ordered for the shelf. "issuer": by name. "updated": newest publication first, an issuer
 * with none last. "next": earliest next event first by the Calendar's own interval (from, then to, so a
 * month, quarter or year sorts inside its span), equal intervals by the event's label then issuer; an
 * issuer with no upcoming date last, by name.
 */
export function sortGroups(
  groups: readonly IssuerGroup[],
  by: SortBy,
  nextOf: (group: IssuerGroup) => NextEventState | undefined,
): IssuerGroup[] {
  const sorted = [...groups];
  if (by === "issuer") return sorted.sort(byName);
  if (by === "updated")
    return sorted.sort((a, b) => comparePublishedAt(updatedAt(b), updatedAt(a)) || byName(a, b));
  const eventOf = (group: IssuerGroup) => {
    const state = nextOf(group);
    return state?.status === "found" ? state.event : undefined;
  };
  return sorted.sort((a, b) => {
    const left = eventOf(a);
    const right = eventOf(b);
    if (!left || !right) return left ? -1 : right ? 1 : byName(a, b);
    return (
      left.from - right.from ||
      left.to - right.to ||
      left.name.localeCompare(right.name) ||
      byName(a, b)
    );
  });
}

/** Rows under headings by sector or by the pathway of the run each draws; the sort holds inside each. */
export function sectionsOf(
  groups: readonly IssuerGroup[],
  by: GroupBy,
): { heading: string; groups: IssuerGroup[] }[] {
  if (by === "none") return [{ heading: "", groups: [...groups] }];
  const sections = new Map<string, IssuerGroup[]>();
  for (const group of groups) {
    const heading =
      by === "sector"
        ? group.standing.sector || "Sector not recorded"
        : group.pathway || group.standing.title || "Pathway not recorded";
    sections.set(heading, [...(sections.get(heading) ?? []), group]);
  }
  const unrecorded = new Set(["Sector not recorded", "Pathway not recorded"]);
  return [...sections]
    .sort(([a], [b]) => Number(unrecorded.has(a)) - Number(unrecorded.has(b)) || a.localeCompare(b))
    .map(([heading, rows]) => ({ heading, groups: rows }));
}

/**
 * What tells a row from another row of the same issuer name (R18-22), by group key. A row whose
 * ticker is its own among them is told apart by that ticker, which the row already draws; any other
 * row gets its pathway and as-of date. A name that is no other row's gets nothing, and no key is
 * ever drawn.
 */
export function sameNameDetails(groups: readonly IssuerGroup[]): Map<string, string> {
  const byName = new Map<string, IssuerGroup[]>();
  for (const group of groups) {
    byName.set(group.standing.name, [...(byName.get(group.standing.name) ?? []), group]);
  }
  const details = new Map<string, string>();
  for (const same of byName.values()) {
    if (same.length < 2) continue;
    for (const group of same) {
      const ticker = group.standing.ticker;
      if (ticker && same.filter((other) => other.standing.ticker === ticker).length === 1) continue;
      const pathway = group.pathway || group.standing.title || "Credit report";
      details.set(group.key, `${pathway} · ${shortAsOfDate(group.standing.date)}`);
    }
  }
  return details;
}
