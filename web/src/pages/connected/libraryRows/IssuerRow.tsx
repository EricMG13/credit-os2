import { useId, useRef, useState } from "react";
import { ChevronDown, ChevronRight } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { StatusShape } from "@/components/status/shapes";
import { cx } from "@/utils/cx";
import { useHasSignal } from "../../../clean-sheet/CleanShell";
import { InlineLimitation } from "../../../clean-sheet/Limitations";
import { TextLink, textLinkClass } from "../../run/TextLink";
import { reportPath, runPathway, type CatalogueRun } from "../publishedReport";
import { isIssuerAssessment, reportDate } from "../issuerEntry";
import { PublishedSource } from "../report/PublishedTrace";
import { asOfDate, shortAsOfDate } from "../runFigures";
import { stated } from "../reportView";
import { CreditView } from "./CreditView";
import { FigureMark, figureName } from "./FigureMark";
import { useFigureTrace } from "./figureTrace";
import type { IssuerGroup, SectorSlot } from "./group";
import { useNextEvent, useSeen } from "./nextEvent";
import { useScopedSnapshots } from "./rowSnapshot";

/** Four horizontal bento columns at 1024px+ (`lg:`); below it, 2 columns on tablet and 1 on phone. */
export const ROW_COLUMNS = "lg:grid-cols-[repeat(3,minmax(0,1fr))_minmax(12.5rem,1.05fr)]";

/** The three figures a row draws, left to right. */
export const FIGURE_KEYS = ["net_leverage", "coverage", "cash"] as const;

const QUIET_LINK = "cs-quiet-link";
const INLINE_LINK = "cs-inline-link";

function QuietIssuerLink({ href, label, issuer }: { href: string; label: string; issuer: string }) {
  return (
    <a href={href} className={cx(textLinkClass(), QUIET_LINK)}>
      <span>
        <span data-text>{label}</span> <span className="sr-only">{`for ${issuer}`}</span>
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

function StateChip({ group }: { group: IssuerGroup }) {
  if (group.state === "Delivered") {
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
    group.state === "No report published"
      ? "ring"
      : group.state === "Test preview"
        ? "triangle"
        : "half-filled circle";
  const label =
    group.state === "Partial"
      ? `Partial · ${shortPathway(group.pathway) || "Specialist"}`
      : group.state;
  return (
    <Badge
      size="sm"
      color={group.state === "Partial" ? "warning" : "gray"}
      icon={<StatusShape shape={shape} />}
      className={group.state === "Partial" ? "gap-1.5 pl-2" : "gap-1 text-text-primary"}
    >
      {label}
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

function Runs({ group }: { group: IssuerGroup }) {
  const labelOf = (e: CatalogueRun) =>
    runPathway(group.runsById.get(e.id) ?? { pathway: null }, e) || e.title || "Credit report";
  const disambiguated = disambiguateTimes(
    group.entries,
    (a, b) => a.date === b.date,
    (entry) => group.runsById.get(entry.id)?.publishedAt,
    (entry, same, time) => {
      const label = labelOf(entry);
      const parts =
        same.length > 1
          ? [new Set(same.map(labelOf)).size > 1 || !time ? label : "", time].filter(Boolean)
          : [];
      return `${entry.date}|${parts.join(", ")}`;
    },
  );
  return (
    <ol className="grid gap-2">
      {disambiguated.map(({ item: entry, same, collides: sameDay, time, dup, pos }, index) => {
        const label = labelOf(entry);
        const parts = sameDay
          ? [new Set(same.map(labelOf)).size > 1 || !time ? label : "", time].filter(Boolean)
          : [];
        const qual = dup ? [...parts, ordinal(pos)].join(", ") : parts.join(", ");
        const linkText = sameDay
          ? `Open report of ${asOfDate(entry.date)} (${qual})`
          : `Open report of ${asOfDate(entry.date)}`;
        return (
          <li key={entry.id} className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-small">
            <time className="cs-num text-text-primary" dateTime={entry.date}>
              {asOfDate(entry.date)}
            </time>
            <span className="text-text-secondary">{label}</span>
            {index === 0 && <Badge color="gray">Latest</Badge>}
            {group.entries.length > 1 && entry.id === group.newest.id && (
              <Badge color="brand">Default</Badge>
            )}
            {sameDay && <Badge color="gray">Same as-of date</Badge>}
            {time && (
              <span className="cs-num font-mono text-caption text-[var(--cs-ink-muted)]">
                {time}
              </span>
            )}
            {group.openable.has(entry.id) ? (
              <TextLink href={reportPath(entry.id)} className={QUIET_LINK}>
                {linkText}
              </TextLink>
            ) : (
              <span className="text-text-tertiary">Not published</span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** The two qualifications on a next event, worded once for the closed row and the opened panel. */
const WITHIN_PERIOD = "Timing falls within the recorded period; the exact date is unresolved.";
const UNPLACED =
  "Some dated rows in this report could not be placed on the Calendar, so an earlier date may exist.";

function NextEventDetail({
  group,
  next,
}: {
  group: IssuerGroup;
  next: ReturnType<typeof useNextEvent>;
}) {
  const { linked } = group;
  if (!linked)
    return <p className="text-small text-gap-text">No report is published to read dates from.</p>;
  const from = `From the report as of ${asOfDate(linked.date)}.`;
  if (next.status === "idle" || next.status === "loading")
    return (
      <p role="status" className="text-small text-text-secondary">
        Loading dates…
      </p>
    );
  if (next.status === "failed")
    return (
      <p className="text-small text-gap-text">
        Dates could not be loaded.{" "}
        <TextLink href={`${reportPath(linked.id)}#calendar`} className={INLINE_LINK}>
          Open the Calendar
        </TextLink>
      </p>
    );
  if (next.status === "unknown")
    return (
      <p className="text-small text-gap-text">
        This report’s dates could not be read against its as-of date to tell which events are
        upcoming.{" "}
        <TextLink href={`${reportPath(linked.id)}#calendar`} className={INLINE_LINK}>
          Open its Calendar
        </TextLink>
        . {from}
      </p>
    );
  if (next.status === "none")
    return (
      <p className="text-small text-gap-text">The report states no upcoming dated event. {from}</p>
    );
  if (!("event" in next)) return null;
  const { event } = next;
  return (
    <div className="grid gap-1 text-small">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <time dateTime={isoDay(event.date)} className="cs-num font-medium text-text-primary">
          {asOfDate(event.date)}
        </time>
        <span className="text-text-secondary">{event.name}</span>
        <PublishedSource href={event.href} name={event.name} linkLabel={`Source for ${event.name}`}>
          View source
        </PublishedSource>
      </p>
      {event.status && <p className="text-caption text-text-secondary">{event.status}</p>}
      {event.withinRecordedPeriod && (
        <p className="text-caption text-text-secondary">{WITHIN_PERIOD}</p>
      )}
      {event.unplaced && (
        <p className="text-caption text-gap-text">
          {UNPLACED}{" "}
          <TextLink href={`${reportPath(linked.id)}#calendar`} className={INLINE_LINK}>
            Open its Calendar
          </TextLink>
        </p>
      )}
      <p className="text-caption text-text-tertiary">{from}</p>
    </div>
  );
}

/** The figures the opened row adds to the three in the collapsed row. */
const MORE = [
  ["leverage", "Gross leverage"],
  ["revenue", "Revenue"],
  ["adjusted_ebitda", "Adjusted EBITDA"],
] as const;

/**
 * One issuer: its newest run's three headline figures, decision slot, run chips, next dated event
 * (read when the row comes into view) and report links in one row; the row opens to the credit
 * view, every run, the event's detail and the figures the row does not show.
 */
export function IssuerRow({
  group,
  sectorSlot,
}: {
  group: IssuerGroup;
  /** The sector's category slot (1 to 8) for its dot; none, no dot. */
  sectorSlot?: SectorSlot;
}) {
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState(false);
  const panel = useId();
  const { newest, linked, published, pathway, entries, related, partial } = group;
  const hasSignal = useHasSignal();
  const load = useScopedSnapshots();
  const trace = useFigureTrace(newest, load);
  const row = useRef<HTMLLIElement>(null);
  const next = useNextEvent(linked?.id, useSeen(row) || opened, load);
  const { metrics } = newest;
  // Published runs, as the run list the link opens counts them.
  const count = group.openable.size || entries.length;
  const runs = `${String(count)} ${count === 1 ? "run" : "runs"}`;
  const [leverage, coverage, cash] = FIGURE_KEYS;
  const reportTitle = pathway || newest.title || "Credit report";
  const reportIdentity = `${reportTitle} · ${asOfDate(newest.date)}`;
  const openVisible = `Open ${shortPathway(pathway || newest.title || "") || "report"} · ${shortAsOfDate(newest.date)}`;
  const figure = (key: string, name: string) => {
    const shown = figureName(key, name, metrics[key]);
    return (
      <FigureMark
        name={name}
        metricKey={key}
        figure={metrics[key]}
        showLabel
        trace={stated(metrics[key]) ? trace.button(key, shown, newest.name) : undefined}
      />
    );
  };
  const disambiguatedRelated =
    related.length > 0
      ? disambiguateTimes(
          related,
          (a, b) =>
            a.catalogue.date === b.catalogue.date &&
            (runPathway(a.run, a.catalogue) || "Credit report") ===
              (runPathway(b.run, b.catalogue) || "Credit report"),
          (item) => item.run.publishedAt,
          (item, _same, time) =>
            `${item.catalogue.date}|${runPathway(item.run, item.catalogue) || "Credit report"}|${time}`,
        )
      : [];
  const allNewer = related.every((item) => item.timing === "Newer report");
  return (
    <li ref={row} className="cs-bento-row">
      <div className="cs-bento-row-inner">
        <div className="cs-bento-head">
          <div className="flex min-w-0 flex-col gap-0.5">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
              <h3 className="font-display text-[16px] leading-snug font-semibold text-text-primary xl:text-[17px]">
                {newest.name}
              </h3>
              <StateChip group={group} />
              {group.state === "Test preview" && partial && (
                <Badge
                  size="sm"
                  color="warning"
                  icon={<StatusShape shape="half-filled circle" />}
                  className="gap-1.5 pl-2"
                >
                  Partial
                </Badge>
              )}
            </div>
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
              {(newest.ticker || newest.sector) && (
                <p className="text-xs text-[var(--cs-ink-muted)]">
                  {newest.ticker}
                  {newest.ticker && newest.sector && " · "}
                  {newest.sector && sectorSlot !== undefined && (
                    <span
                      aria-hidden="true"
                      data-sector-dot=""
                      data-sector-slot={sectorSlot}
                      className="cs-sector-dot"
                    />
                  )}
                  {newest.sector}
                </p>
              )}
              {newest.period && newest.period !== newest.date && (
                <span className="text-xs text-[var(--cs-ink-muted)]">{`Period ${newest.period}`}</span>
              )}
              <span className="text-xs text-[var(--cs-ink-secondary)]">
                {group.state !== "Partial" && (
                  <>
                    <span>{pathway || "Pathway not recorded"}</span>
                    <span aria-hidden="true"> · </span>
                  </>
                )}
                <time className="cs-num" dateTime={newest.date}>
                  {asOfDate(newest.date)}
                </time>
              </span>
              {partial && (
                <span className="text-xs text-[var(--color-warning-text)]">
                  No standard issuer report
                </span>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            {published && (
              <div className="cs-library-action">
                {related.length > 0 && (
                  <span>
                    {isIssuerAssessment(published) ? "Standard assessment" : "Selected report"}
                  </span>
                )}
                <a href={reportPath(newest.id)} className="cs-report-link">
                  <span>
                    {openVisible}{" "}
                    <span className="sr-only">
                      {`— ${newest.name}, ${reportTitle}, ${asOfDate(newest.date)}`}
                    </span>
                  </span>
                </a>
              </div>
            )}
            {disambiguatedRelated.length > 0 && (
              <div className="cs-library-related">
                <span className="font-medium text-[var(--cs-ink-muted)]">
                  {allNewer && related.length === 1
                    ? "Latest report"
                    : allNewer
                      ? "Newer reports"
                      : "Other reports"}
                </span>
                <ul
                  aria-label={`Other reports, ${newest.name}`}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1"
                >
                  {disambiguatedRelated.map(
                    ({ item: { catalogue, run, timing }, collides, time, dup, pos }) => {
                      const pw = runPathway(run, catalogue) || "Credit report";
                      const hasDate = Boolean(reportDate(catalogue.date));
                      const qual = collides
                        ? [time, dup ? ordinal(pos) : ""].filter(Boolean).join(", ")
                        : "";
                      const prefix = allNewer
                        ? ""
                        : `${timing === "Newer report" ? "Newer" : timing} · `;
                      const visible = `${prefix}${shortPathway(pw)} · ${hasDate ? shortAsOfDate(catalogue.date) : "Date unavailable"}${qual ? ` (${qual})` : ""}`;
                      const longDate = hasDate
                        ? asOfDate(catalogue.date)
                        : "As-of date unavailable";
                      return (
                        <li key={catalogue.id}>
                          <a
                            href={reportPath(run.folder)}
                            className={cx(textLinkClass(), QUIET_LINK)}
                          >
                            <span>
                              <span data-text>{visible}</span>
                              <span className="sr-only">{`, ${newest.name}, ${pw}, ${longDate}`}</span>
                            </span>
                          </a>
                        </li>
                      );
                    },
                  )}
                </ul>
              </div>
            )}
            <button
              type="button"
              aria-expanded={open}
              aria-controls={open ? panel : undefined}
              onClick={() => {
                setOpen((was) => !was);
                setOpened(true);
              }}
              className="inline-flex min-h-9 cursor-pointer items-center gap-1 rounded-[var(--cs-radius-control)] border border-[var(--cs-border-control)] bg-[var(--cs-surface-muted)] px-2.5 text-xs font-medium whitespace-nowrap text-[var(--cs-ink-secondary)] transition-colors hover:border-[var(--cs-ink-secondary)] hover:bg-[var(--cs-surface-well)] hover:text-[var(--cs-ink)] max-[480px]:min-h-11"
            >
              <span className="cs-num">
                {runs}
                <span className="sr-only">
                  {`, ${open ? "Hide" : "Show"} runs and detail for ${newest.name}`}
                </span>
              </span>
              {open ? (
                <ChevronDown aria-hidden className="size-3.5 shrink-0" />
              ) : (
                <ChevronRight aria-hidden className="size-3.5 shrink-0" />
              )}
            </button>
          </div>
        </div>
        <div className={`cs-bento-grid grid grid-cols-1 gap-2 sm:grid-cols-2 ${ROW_COLUMNS}`}>
          {published ? (
            <>
              {figure(leverage, "Net leverage")}
              {figure(coverage, "Interest cover")}
              {figure(cash, "Liquidity (cash)")}
              <div className="cs-figure-cell">
                <span className="text-xs font-medium text-[var(--cs-ink-secondary)]">
                  Next event
                </span>
                <div className="flex min-w-0 flex-1 flex-col justify-between gap-1">
                  <div className="flex min-w-0 flex-col gap-0.5">
                    {(next.status === "idle" || next.status === "loading") && (
                      <span className="text-xs text-[var(--cs-ink-muted)]">Checking dates…</span>
                    )}
                    {next.status === "unknown" && (
                      <span className="text-xs text-[var(--cs-ink-secondary)]">
                        Calendar dates unverified
                      </span>
                    )}
                    {next.status === "failed" && (
                      <span className="text-xs text-[var(--cs-ink-secondary)]">
                        Dates unavailable
                      </span>
                    )}
                    {next.status === "none" && (
                      <span className="text-xs text-[var(--cs-ink-secondary)]">
                        No upcoming date stated
                      </span>
                    )}
                    {"event" in next && (
                      <p className="m-0 flex min-w-0 flex-wrap items-baseline gap-x-1.5 text-small wrap-anywhere">
                        <time
                          dateTime={isoDay(next.event.date)}
                          className="cs-num font-medium text-[var(--cs-ink)]"
                        >
                          {asOfDate(next.event.date)}
                        </time>
                        <span className="text-[var(--cs-ink-secondary)]">{next.event.name}</span>
                      </p>
                    )}
                    {"event" in next && next.event.withinRecordedPeriod && (
                      <span className="text-caption text-text-secondary">{WITHIN_PERIOD}</span>
                    )}
                    {"event" in next && next.event.unplaced && (
                      <span className="text-caption text-gap-text">{UNPLACED}</span>
                    )}
                  </div>
                  <QuietIssuerLink
                    href={`${reportPath(newest.id)}#calendar`}
                    label="Open Calendar"
                    issuer={newest.name}
                  />
                </div>
              </div>
            </>
          ) : (
            <div className="col-span-full">
              <InlineLimitation label="Unpublished run">
                <span>Needs a published report</span> — run as of{" "}
                <span className="cs-num">{asOfDate(newest.date)}</span> is not published, so credit
                figures and calendar dates appear after delivery.
              </InlineLimitation>
            </div>
          )}
        </div>
      </div>
      {trace.notes}
      {open && (
        <div
          id={panel}
          className="grid gap-4 border-t border-border-hairline p-4 sm:px-5 sm:py-4 lg:grid-cols-2"
        >
          <div className="grid min-w-0 content-start gap-4">
            <section
              aria-label={`Credit view, ${newest.name}`}
              className="grid min-w-0 content-start gap-2"
            >
              <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
                <h4 className="text-small font-medium text-text-primary">Credit view</h4>
                <span className="cs-num text-caption text-[var(--cs-ink-muted)]">
                  {reportIdentity}
                </span>
              </div>
              <CreditView
                run={published}
                date={newest.date}
                issuer={newest.name}
                pathway={reportTitle}
                showUnavailableFinding={!group.assessmentUnavailable}
                load={load}
              />
            </section>
            <section
              aria-label={`Next dated event, ${newest.name}`}
              className="grid min-w-0 content-start gap-2"
            >
              <h4 className="text-small font-medium text-text-primary">Next dated event</h4>
              <NextEventDetail group={group} next={next} />
            </section>
          </div>
          <section aria-label={`Runs, ${newest.name}`} className="grid min-w-0 content-start gap-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="text-small font-medium text-text-primary">Runs, newest first</h4>
              {(linked || hasSignal) && (
                <div className="flex flex-wrap items-center gap-3">
                  {hasSignal && (
                    <QuietIssuerLink
                      href={`/signal?issuer=${encodeURIComponent(newest.name)}`}
                      label="Discuss in Signal"
                      issuer={newest.name}
                    />
                  )}
                  {linked && (
                    <QuietIssuerLink
                      href={`${reportPath(linked.id)}#history`}
                      label="Open full history"
                      issuer={newest.name}
                    />
                  )}
                </div>
              )}
            </div>
            {group.entries.length > 1 && (
              <p className="text-caption text-[var(--cs-ink-muted)]">
                {group.assessmentUnavailable
                  ? "Newest available report selected by default."
                  : "Standard assessment selected by default."}
              </p>
            )}
            <Runs group={group} />
          </section>
          <section
            aria-label={`More figures, ${newest.name}`}
            className="grid min-w-0 gap-2 lg:col-span-2"
          >
            <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
              <h4 className="text-small font-medium text-text-primary">More figures</h4>
              <span className="cs-num text-caption text-[var(--cs-ink-muted)]">
                {reportIdentity}
              </span>
            </div>
            <dl
              aria-label={`More figures, ${newest.name}`}
              className="grid grid-cols-1 gap-2 sm:grid-cols-3"
            >
              {MORE.map(([key, name]) => {
                const fig = metrics[key];
                const shown = figureName(key, name, fig);
                return (
                  <FigureMark
                    key={key}
                    name={name}
                    metricKey={key}
                    figure={fig}
                    showLabel
                    definitionTerm
                    trace={stated(fig) ? trace.button(key, shown, newest.name) : undefined}
                  />
                );
              })}
            </dl>
          </section>
        </div>
      )}
    </li>
  );
}
