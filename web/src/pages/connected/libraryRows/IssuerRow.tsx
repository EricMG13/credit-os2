import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, Rss01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { Skeleton } from "@/components/gap/Skeleton";
import { StatusShape } from "@/components/status/shapes";
import { cx } from "@/utils/cx";
import { periodLabel } from "@/utils/periodLabel";
import { useHasSignal } from "../../../clean-sheet/CleanShell";
import { textLinkClass } from "../../run/TextLink";
import { reportPath, runPathway, type CatalogueRun } from "../publishedReport";
import { asOfDate, shortAsOfDate } from "../runFigures";
import type { IssuerGroup, RunState, SectorSlot } from "./group";
import { useSeen, type NextEventState } from "./nextEvent";
import { coverageHref, newsCount, type ShelfIndex } from "./shelf";

/**
 * The shelf's columns at 1024px and up: issuer, latest report, period, state, runs, next event,
 * news, links. Rows are dense list rows (40px minimum), not cards.
 */
export const ROW_GRID =
  "lg:grid-cols-[minmax(14rem,1.5fr)_minmax(0,1fr)_5.25rem_6.5rem_5rem_minmax(0,1.5fr)_3rem_4.5rem] xl:grid-cols-[minmax(14rem,1.6fr)_minmax(0,1.1fr)_5.25rem_7.5rem_5rem_minmax(0,1.5fr)_3rem_7rem]";

/** The column names, in grid order; the last column (Open, View in Coverage) is named for a screen reader only. */
const COLUMNS = [
  "Issuer",
  "Latest report",
  "Period",
  "State",
  "Runs",
  "Next event",
  "News",
  "",
] as const;

/**
 * Column labels drawn once above a list of rows. They are the table's column headers (WCAG 1.3.1),
 * exposed to a screen reader and visible from 1024px up.
 */
export function ShelfHeader() {
  return (
    <div
      role="row"
      className={`hidden gap-x-3 border-b border-[var(--cs-border)] px-3 py-1.5 text-caption font-medium text-[var(--cs-ink-muted)] lg:grid ${ROW_GRID}`}
    >
      {COLUMNS.map((name, at) => (
        <span key={name || String(at)} role="columnheader">
          {name || <span className="sr-only">Open and View in Coverage</span>}
        </span>
      ))}
    </div>
  );
}

/**
 * One value of a row, a cell of the table. Where the value alone does not say what it is (a date,
 * a period), `label` is read before it, so it never depends on the header being in reach.
 */
function Cell({
  label,
  className,
  children,
}: {
  label?: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div role="cell" className={className}>
      {label && <span className="sr-only">{`${label}: `}</span>}
      {children}
    </div>
  );
}

const QUIET_LINK = "cs-quiet-link";

function QuietLink({ href, label, context }: { href: string; label: string; context: string }) {
  return (
    <a href={href} className={cx(textLinkClass(), QUIET_LINK)}>
      <span>
        <span data-text>{label}</span> <span className="sr-only">{`for ${context}`}</span>
      </span>
    </a>
  );
}

export const shortPathway = (label: string) =>
  label
    .replace(/ (?:credit assessment|credit snapshot|selection)$/i, "")
    .replace("Credit screening", "Screening");

/** A machine date only for a full calendar day; any other module-written date is text alone. */
const isoDay = (date: string) => (/^\d{4}-\d{2}-\d{2}$/.test(date) ? date : undefined);

/**
 * An exact date draws in the as-of form, "22 Jan 2027" (R18-21); a month, quarter or year draws in
 * period notation.
 */
const eventDateLabel = (date: string) => (isoDay(date) ? shortAsOfDate(date) : periodLabel(date));

/**
 * One run's state as a chip: the shape and the state word say it, never colour alone. The word
 * alone is drawn (R18-18); a partial report's pathway is in its title and in the Latest report cell.
 */
function StateChip({ state, pathway }: { state: RunState; pathway: string }) {
  if (state === "Delivered") {
    return (
      <Badge
        size="sm"
        color="gray"
        icon={
          <span className="inline-flex text-success-mark">
            <StatusShape shape="filled circle" />
          </span>
        }
        className="gap-1.5 border border-[var(--cs-border-strong)] bg-[var(--cs-surface-muted)] pl-2 text-[var(--cs-ink)] ring-0"
      >
        Delivered
      </Badge>
    );
  }
  const shape =
    state === "No report published"
      ? "ring"
      : state === "Test preview"
        ? "triangle"
        : "half-filled circle";
  const reason = state === "Partial" ? `Partial · ${shortPathway(pathway) || "Specialist"}` : state;
  return (
    <Badge
      size="sm"
      color={state === "Partial" ? "warning" : "gray"}
      icon={<StatusShape shape={shape} />}
      className={cx(
        "max-w-full min-w-0",
        state === "Partial" ? "gap-1.5 pl-2" : "gap-1 text-text-primary",
      )}
    >
      <span className="truncate" title={reason}>
        {state}
      </span>
    </Badge>
  );
}

export const ordinal = (n: number) => {
  const rule = new Intl.PluralRules("en", { type: "ordinal" }).select(n);
  return `${String(n)}${rule === "one" ? "st" : rule === "two" ? "nd" : rule === "few" ? "rd" : "th"}`;
};
const utcTime = (at: string | null | undefined, seconds: boolean) => {
  const ms = at ? Date.parse(at) : Number.NaN;
  return Number.isFinite(ms)
    ? `${new Date(ms).toISOString().slice(11, seconds ? 19 : 16)} UTC`
    : "";
};

export function disambiguateTimes<T>(
  items: readonly T[],
  sameGroup: (a: T, b: T) => boolean,
  publishedAtOf: (item: T) => string | null | undefined,
  extraKeyOf: (item: T, same: readonly T[], time: string) => string,
) {
  const rows = items.map((item) => {
    const same = items.filter((other) => sameGroup(item, other));
    const collides = same.length > 1;
    const withTime = same.filter((other) => Boolean(utcTime(publishedAtOf(other), false)));
    const times = new Set(withTime.map((other) => utcTime(publishedAtOf(other), false)));
    const time = collides ? utcTime(publishedAtOf(item), times.size < withTime.length) : "";
    const key = extraKeyOf(item, same, time);
    return { item, same, collides, time, key };
  });
  const seen = new Map<string, number>();
  return rows.map(({ item, same, collides, time, key }) => {
    const pos = (seen.get(key) ?? 0) + 1;
    if (collides) seen.set(key, pos);
    const dup = collides && rows.filter((r) => r.key === key).length > 1;
    return { item, same, collides, time, dup, pos };
  });
}

/** The two qualifications on a next event, worded once for the row. */
const WITHIN_PERIOD = "Timing falls within the recorded period; the exact date is unresolved.";
const UNPLACED =
  "Some dated rows in this report could not be placed on the Calendar, so an earlier date may exist.";

/** The next dated event as date and short label, or the reason there is none; never an invented date. */
function NextEventCell({ group, next }: { group: IssuerGroup; next: NextEventState }) {
  if (!group.linked)
    return <span className="text-xs text-[var(--cs-ink-muted)]">No report to read dates from</span>;
  // Not read yet: a skeleton in the shape of the date and name, never a dash (R18-20).
  if (next.status === "idle" || next.status === "loading")
    return (
      <div className="w-32 max-w-full">
        <Skeleton lines={1} />
        <span className="sr-only">
          {next.status === "idle"
            ? "Dates are read when the row comes into view"
            : "Checking dates…"}
        </span>
      </div>
    );
  if (next.status === "unknown")
    return (
      <span className="text-xs text-[var(--cs-ink-secondary)]">Calendar dates unverified</span>
    );
  if (next.status === "failed")
    return <span className="text-xs text-[var(--cs-ink-secondary)]">Dates unavailable</span>;
  if (next.status === "none")
    return <span className="text-xs text-[var(--cs-ink-secondary)]">No upcoming event</span>;
  if (!("event" in next)) return null;
  const { event } = next;
  return (
    <div className="flex min-w-0 flex-col" title={event.name}>
      <p className="m-0 grid min-w-0 grid-cols-1 items-baseline gap-x-1.5 text-xs @[15rem]:grid-cols-[5.25rem_minmax(0,1fr)]">
        <time
          dateTime={isoDay(event.date)}
          className="cs-num font-medium whitespace-nowrap text-[var(--cs-ink)]"
        >
          {eventDateLabel(event.date)}
        </time>
        <span className="line-clamp-2 break-words text-[var(--cs-ink-secondary)] @[15rem]:line-clamp-1">
          {event.name}
        </span>
      </p>
      {(event.withinRecordedPeriod || event.unplaced) && (
        <span className="text-caption text-text-secondary">
          <span
            aria-hidden="true"
            title={`${event.withinRecordedPeriod ? WITHIN_PERIOD : ""} ${event.unplaced ? UNPLACED : ""}`.trim()}
          >
            {[
              event.withinRecordedPeriod && "Date unresolved",
              event.unplaced && "Earlier date possible",
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
          {event.withinRecordedPeriod && <span className="sr-only">{WITHIN_PERIOD}</span>}
          {event.unplaced && <span className="sr-only">{UNPLACED}</span>}
        </span>
      )}
    </div>
  );
}

/** The news count: the service's number where Signal links the issuer, a dash and no number where not. */
function NewsCell({ count, issuer }: { count: number | undefined; issuer: string }) {
  if (count === undefined)
    return (
      <span className="cs-num text-xs text-[var(--cs-ink-muted)]">
        <span aria-hidden="true">–</span>
        <span className="sr-only">{`News not available for ${issuer}`}</span>
      </span>
    );
  return (
    <span className="cs-num inline-flex items-center gap-1 text-small text-[var(--cs-ink)]">
      <Rss01 aria-hidden="true" className="size-3.5 flex-none text-text-tertiary" />
      <span>{String(count)}</span>
      <span className="sr-only">{`${count === 1 ? "story" : "stories"} in 7 days for ${issuer}`}</span>
    </span>
  );
}

function Runs({ group }: { group: IssuerGroup }) {
  const labelOf = (e: CatalogueRun) =>
    runPathway(group.runsById.get(e.id) ?? { pathway: null }, e) || e.title || "Credit report";
  /** What tells same-day runs apart: the pathway where they differ or no time does, then the time. */
  const partsOf = (entry: CatalogueRun, same: readonly CatalogueRun[], time: string) =>
    same.length > 1
      ? [new Set(same.map(labelOf)).size > 1 || !time ? labelOf(entry) : "", time].filter(Boolean)
      : [];
  const disambiguated = disambiguateTimes(
    group.entries,
    (a, b) => a.date === b.date,
    (entry) => group.runsById.get(entry.id)?.publishedAt,
    (entry, same, time) => `${entry.date}|${partsOf(entry, same, time).join(", ")}`,
  );
  return (
    <ol className="grid gap-2">
      {disambiguated.map(({ item: entry, same, collides: sameDay, time, dup, pos }) => {
        const label = labelOf(entry);
        const parts = partsOf(entry, same, time);
        const qual = dup ? [...parts, ordinal(pos)].join(", ") : parts.join(", ");
        const identity = `${asOfDate(entry.date)}, ${label}${qual ? ` (${qual})` : ""}`;
        const state = group.runStates.get(entry.id) ?? "No report published";
        const open = group.openable.has(entry.id);
        const link = (suffix: string, text: string) => (
          <a href={`${reportPath(entry.id)}${suffix}`} className={cx(textLinkClass(), QUIET_LINK)}>
            <span>
              <span data-text>{text}</span>
              <span className="sr-only">{` for ${group.standing.name}, run of ${identity}`}</span>
            </span>
          </a>
        );
        return (
          <li key={entry.id} className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-small">
            <time className="cs-num text-text-primary" dateTime={entry.date}>
              {asOfDate(entry.date)}
            </time>
            <span className="text-text-secondary">{label}</span>
            {entry.period && (
              <span className="cs-num text-text-secondary">{periodLabel(entry.period)}</span>
            )}
            <StateChip state={state} pathway={label} />
            {entry.id === group.latestPublishedId && <Badge color="gray">Latest</Badge>}
            {sameDay && <Badge color="gray">Same as-of date</Badge>}
            {time && (
              <span className="cs-num font-mono text-caption text-[var(--cs-ink-muted)]">
                {time}
              </span>
            )}
            {open ? (
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                {link("", "Open report")}
                {link("#changes", "Changes")}
                {link("#deliverables", "Deliverables")}
              </span>
            ) : (
              <span className="text-text-tertiary">Not published</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/**
 * One issuer on the shelf, in one compact row: issuer, ticker and sector; its latest published
 * report as pathway, period and state; its run count; the next dated event; the news count; Open
 * and View in Coverage. The run count opens every run of every pathway, each with its state and its
 * own Open, Changes and Deliverables links.
 */
export function IssuerRow({
  group,
  sectorSlot,
  news,
  next,
  wantNext,
  sameName,
}: {
  group: IssuerGroup;
  /** The sector's category slot (1 to 8) for its dot; none, no dot. */
  sectorSlot?: SectorSlot;
  /** The reply's news by Library key; absent where Signal answered nothing. */
  news?: ShelfIndex["news"];
  /** The next event of the report this row links to, as the shelf has read it. */
  next: NextEventState;
  /** Asks the shelf to read that report's dates. */
  wantNext?: (folder: string) => void;
  /** What tells this row from another of the same name (R18-22), drawn under the name; none where the name is its own. */
  sameName?: string;
}) {
  const [open, setOpen] = useState(false);
  const panel = useId();
  const { standing, linked, published, pathway, entries } = group;
  const hasSignal = useHasSignal();
  const row = useRef<HTMLLIElement>(null);
  const seen = useSeen(row);
  const linkedId = linked?.id;
  useEffect(() => {
    if ((seen || open) && linkedId && wantNext) wantNext(linkedId);
  }, [seen, open, linkedId, wantNext]);
  const count = entries.length;
  const reportTitle = pathway || standing.title || "Credit report";
  const reportIdentity = `${reportTitle} · ${shortAsOfDate(standing.date)}`;
  // Nothing of an unpublished run stands for the issuer: no date, no period, only the state.
  const period = published && standing.period ? periodLabel(standing.period) : "";
  const stories = newsCount(group, news);
  return (
    <li ref={row}>
      <div
        role="row"
        className={`grid min-h-10 grid-cols-1 items-center gap-x-3 gap-y-1 px-3 py-1.5 hover:bg-[var(--cs-surface-muted)] sm:grid-cols-2 ${ROW_GRID}`}
      >
        <Cell className="flex min-w-0 flex-col">
          <h3
            className="font-display text-[14px] leading-tight font-semibold break-words text-text-primary"
            title={standing.name}
          >
            {published ? (
              <a
                href={reportPath(standing.id)}
                className="cs-name-link line-clamp-2 -my-2 block py-2"
              >
                {standing.name}
              </a>
            ) : (
              <span className="line-clamp-2 block">{standing.name}</span>
            )}
          </h3>
          {(standing.ticker || standing.sector) && (
            <p className="truncate text-caption text-[var(--cs-ink-muted)]">
              {standing.ticker}
              {standing.ticker && standing.sector && " · "}
              {standing.sector && sectorSlot !== undefined && (
                <span
                  aria-hidden="true"
                  data-sector-dot=""
                  data-sector-slot={sectorSlot}
                  className="cs-sector-dot"
                />
              )}
              {standing.sector}
            </p>
          )}
          {sameName && (
            <p
              data-testid="same-name-detail"
              className="truncate text-caption text-[var(--cs-ink-secondary)]"
              title={sameName}
            >
              {sameName}
            </p>
          )}
        </Cell>
        <Cell
          label="Latest report"
          className="flex min-w-0 flex-col text-xs leading-tight text-[var(--cs-ink-secondary)]"
        >
          {published ? (
            <>
              <span className="block break-words" title={reportTitle}>
                {reportTitle}
              </span>
              <time className="cs-num block" dateTime={standing.date}>
                {shortAsOfDate(standing.date)}
              </time>
            </>
          ) : (
            <span className="text-[var(--cs-ink-muted)]">
              <span aria-hidden="true">–</span>
              <span className="sr-only">No published report</span>
            </span>
          )}
        </Cell>
        <Cell
          label="Period"
          className="cs-num text-xs whitespace-nowrap text-[var(--cs-ink-secondary)]"
        >
          {period || (
            <>
              <span aria-hidden="true">–</span>
              <span className="sr-only">Period not stated</span>
            </>
          )}
        </Cell>
        <Cell className="min-w-0">
          <StateChip state={group.state} pathway={pathway} />
        </Cell>
        <Cell>
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? panel : undefined}
            onClick={() => {
              setOpen((was) => !was);
            }}
            className="inline-flex min-h-8 cursor-pointer items-center gap-1 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] bg-[var(--cs-surface-muted)] px-2 text-xs font-medium whitespace-nowrap text-[var(--cs-ink-secondary)] transition-colors hover:border-[var(--cs-ink-secondary)] hover:bg-[var(--cs-surface-well)] hover:text-[var(--cs-ink)]"
          >
            <span className="cs-num">
              {`${String(count)} ${count === 1 ? "run" : "runs"}`}
              <span className="sr-only">
                {`, ${open ? "Hide" : "Show"} runs for ${standing.name}`}
              </span>
            </span>
            {open ? (
              <ChevronDown aria-hidden className="size-3.5 shrink-0" />
            ) : (
              <ChevronRight aria-hidden className="size-3.5 shrink-0" />
            )}
          </button>
        </Cell>
        <Cell label="Next event" className="@container min-w-0">
          <NextEventCell group={group} next={next} />
        </Cell>
        <Cell>
          <NewsCell count={stories} issuer={standing.name} />
        </Cell>
        <Cell className="flex flex-col items-end gap-0.5 xl:flex-row xl:items-center xl:justify-end xl:gap-3">
          {published && (
            <Button
              href={reportPath(standing.id)}
              color="link-color"
              size="sm"
              className="min-h-8 min-w-9 justify-center"
            >
              Open <span className="sr-only">{`${reportIdentity} — ${standing.name}`}</span>
            </Button>
          )}
          <a href={coverageHref(group)} className={cx(textLinkClass(), QUIET_LINK)}>
            <span>
              <span className="sr-only">View in</span> <span data-text>Coverage</span>{" "}
              <span className="sr-only">{`for ${standing.name}`}</span>
            </span>
          </a>
        </Cell>
      </div>
      {open && (
        <div role="row">
          <div role="cell" aria-colspan={COLUMNS.length}>
            <section
              id={panel}
              aria-label={`Runs, ${standing.name}`}
              className="grid min-w-0 content-start gap-2 border-t border-[var(--cs-border)] bg-[var(--cs-surface-muted)] px-3 py-2"
            >
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h4 className="text-small font-medium text-text-primary">
                  Runs across pathways, newest first
                </h4>
                {hasSignal && (
                  <QuietLink
                    href={`/signal?issuer=${encodeURIComponent(standing.name)}`}
                    label="Discuss in Signal"
                    context={standing.name}
                  />
                )}
              </div>
              <Runs group={group} />
            </section>
          </div>
        </div>
      )}
    </li>
  );
}
