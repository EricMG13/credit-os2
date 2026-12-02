import type { PaletteDestination } from "../../../clean-sheet/CommandPalette";
import { reportPath, runPathway } from "../publishedReport";
import type { IssuerGroup } from "../libraryRows/group";
import { disambiguateTimes, ordinal, shortPathway } from "../libraryRows/IssuerRow";
import { asOfDate, shortAsOfDate } from "../runFigures";

const words = (parts: readonly (string | undefined)[]) => parts.filter(Boolean).join(" ");

function issuerItem(group: IssuerGroup): PaletteDestination {
  return {
    id: `issuer-${group.key}`,
    label: group.newest.name,
    href: group.published
      ? reportPath(group.newest.id)
      : `/?q=${encodeURIComponent(group.newest.name)}`,
    group: "Issuers",
    detail: group.published
      ? `${shortPathway(group.pathway || group.newest.title || "") || "Credit report"} · ${asOfDate(group.newest.date)}`
      : "No report published · Filter in Library",
    keywords: words([
      group.newest.ticker ?? "",
      group.newest.sector,
      group.newest.period,
      group.pathway,
      group.newest.date,
      asOfDate(group.newest.date),
      shortAsOfDate(group.newest.date),
    ]),
  };
}

function relatedItems(group: IssuerGroup): PaletteDestination[] {
  return disambiguateTimes(
    group.related,
    (a, b) =>
      a.catalogue.date === b.catalogue.date &&
      (runPathway(a.run, a.catalogue) || a.catalogue.title || "Credit report") ===
        (runPathway(b.run, b.catalogue) || b.catalogue.title || "Credit report"),
    (item) => item.run.publishedAt,
    (item, _same, time) =>
      `${item.catalogue.date}|${runPathway(item.run, item.catalogue) || item.catalogue.title || "Credit report"}|${time}`,
  ).map(({ item: { catalogue, run, timing }, collides, time, dup, pos }) => {
    const pw = runPathway(run, catalogue) || catalogue.title || "Credit report";
    const qual = collides ? [time, dup ? ordinal(pos) : ""].filter(Boolean).join(", ") : "";
    return {
      id: `issuer-${group.key}-rel-${catalogue.id}`,
      label: `${group.newest.name} · ${shortPathway(pw) || "Credit report"}`,
      href: reportPath(run.folder),
      group: "Issuers",
      detail: `${timing === "Newer report" ? "Newer" : timing} · ${asOfDate(catalogue.date)}${qual ? ` (${qual})` : ""}`,
      keywords: words([
        group.newest.ticker ?? "",
        group.newest.sector,
        catalogue.period,
        pw,
        catalogue.date,
        asOfDate(catalogue.date),
        shortAsOfDate(catalogue.date),
      ]),
    };
  });
}

/** The command palette's destinations for every issuer: its drawn report, then its related reports. */
export function libraryQuickItems(groups: readonly IssuerGroup[]): PaletteDestination[] {
  return groups.flatMap((group) => [issuerItem(group), ...relatedItems(group)]);
}
