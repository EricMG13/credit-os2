import { useEffect } from "react";
import type { IssuerGroup, SectorSlot } from "./group";
import { IssuerRow, ShelfHeader } from "./IssuerRow";
import { localDay, useNextEvents } from "./nextEvent";
import { useScopedSnapshots } from "./rowSnapshot";
import {
  sameNameDetails,
  sectionsOf,
  sortGroups,
  type GroupBy,
  type ShelfIndex,
  type SortBy,
} from "./shelf";

/**
 * The shelf: one row per issuer, sorted and grouped as asked. It owns the next-event reads so a
 * sort by next event and each row's cell draw the same answer, and it reads every row's report only
 * when that sort is chosen; otherwise a row's report is read once the row is in view or opened.
 */
export function ShelfList({
  rows,
  sort,
  groupBy,
  news,
  slots,
  today = localDay(),
}: {
  rows: readonly IssuerGroup[];
  sort: SortBy;
  groupBy: GroupBy;
  news: ShelfIndex["news"];
  slots: ReadonlyMap<string, SectorSlot>;
  /** The day an event must be on or after to be "next" (YYYY-MM-DD); the browser's date unless a test sets it. */
  today?: string;
}) {
  const load = useScopedSnapshots();
  const { stateOf, want } = useNextEvents(load, today);
  useEffect(() => {
    if (sort !== "next") return;
    for (const group of rows) if (group.linked) want(group.linked.id);
  }, [sort, rows, want]);
  const sameName = sameNameDetails(rows);
  const sections = sectionsOf(
    sortGroups(rows, sort, (group) => stateOf(group.linked?.id)),
    groupBy,
  );
  return (
    <div className="grid gap-3">
      {groupBy === "none" && <h2 className="sr-only">Issuers</h2>}
      {sections.map(({ heading, groups }) => {
        const list = (
          <div
            role="table"
            aria-label={heading ? `Issuers, ${heading}` : "Issuers"}
            className="overflow-hidden rounded-[var(--cs-radius-card)] border border-[var(--cs-border)] bg-[var(--cs-surface)]"
          >
            <ShelfHeader />
            <ul role="rowgroup" className="divide-y divide-[var(--cs-border)]">
              {groups.map((group) => (
                <IssuerRow
                  key={group.key}
                  group={group}
                  sectorSlot={slots.get(group.standing.sector)}
                  news={news}
                  next={stateOf(group.linked?.id)}
                  wantNext={want}
                  sameName={sameName.get(group.key)}
                />
              ))}
            </ul>
          </div>
        );
        return heading ? (
          <section key={heading} aria-label={heading} className="grid gap-1.5">
            <h2 className="text-small font-medium text-text-secondary">
              {heading}
              <span className="cs-num ml-2 text-caption text-text-tertiary">{groups.length}</span>
            </h2>
            {list}
          </section>
        ) : (
          <div key="all">{list}</div>
        );
      })}
    </div>
  );
}
