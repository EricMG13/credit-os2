import type { LibraryIndex } from "../publishedReport";
import { reportDate } from "../issuerEntry";
import { comparePublishedAt, type IssuerGroup } from "./group";
import type { NextEventState } from "./nextEvent";

/** What Signal says about one issuer's news: only the fields a shelf row reads. */
export type ShelfNews = {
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
export const libraryKeyOf = (group: IssuerGroup) => group.key.replace(/^(?:issuer|folder):/, "");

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
  a.newest.name.localeCompare(b.newest.name) || a.key.localeCompare(b.key);

/** The next event's calendar day, only where the module wrote a full day; otherwise none. */
function eventDay(state: NextEventState | undefined) {
  return state?.status === "found" ? reportDate(state.event.date) : "";
}

/**
 * The groups ordered for the shelf. "issuer": by name. "updated": newest publication first, an issuer
 * with none last. "next": earliest next event first, equal dates by the event's label then issuer;
 * an issuer with no upcoming date, or one the module wrote without a full day, last by name.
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
  return sorted.sort((a, b) => {
    const left = eventDay(nextOf(a));
    const right = eventDay(nextOf(b));
    if (left !== right) return left === "" ? 1 : right === "" ? -1 : left.localeCompare(right);
    if (left === "") return byName(a, b);
    const names = (g: IssuerGroup) => {
      const state = nextOf(g);
      return state?.status === "found" ? state.event.name : "";
    };
    return names(a).localeCompare(names(b)) || byName(a, b);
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
        ? group.newest.sector || "Sector not recorded"
        : group.pathway || group.newest.title || "Pathway not recorded";
    sections.set(heading, [...(sections.get(heading) ?? []), group]);
  }
  return [...sections]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([heading, rows]) => ({ heading, groups: rows }));
}
