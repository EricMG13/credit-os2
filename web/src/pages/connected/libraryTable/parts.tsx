import { useId } from "react";
import type { ReactElement, ReactNode } from "react";
import { UNPLACED } from "./qualifiers";
import { textLinkClass } from "@/pages/run/TextLink";

type GroupHeaderProps = {
  l1: string;
  count: number;
  collapsed: boolean;
  onToggle: () => void;
};

/** The full-row header of one sector group: a disclosure button reading "<l1> (<count>)". */
export function GroupHeader({ l1, count, collapsed, onToggle }: GroupHeaderProps): ReactElement {
  return (
    <button
      type="button"
      aria-expanded={!collapsed}
      onClick={onToggle}
      className="sticky left-0 inline-flex min-h-8 cursor-pointer items-center gap-2 bg-surface-subtle font-medium"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        width="12"
        height="12"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
      >
        <path d={collapsed ? "M6 3l5 5-5 5" : "M3 6l5 5 5-5"} />
      </svg>
      {`${l1} (${String(count)})`}
    </button>
  );
}

const LINK = textLinkClass();

type RunsPartProps = {
  /** A run without a published report has no hrefs, and draws its label alone. */
  runs: readonly {
    id: string;
    label: string;
    changesHref?: string;
    deliverablesHref?: string;
    /** The analyst mark of this run's own line (PD-6). */
    mark?: ReactNode;
  }[];
  /** The drawn run's catalogue sector, for an issuer the RV book does not hold (C-O22). */
  runSector?: string;
  /** Drawn above the runs when Signal is hosted: the issuer's name and its Signal address. */
  signal?: { issuer: string; href: string };
  coverageHref?: string;
  /** The sentences qualifying the issuer's next event, each on its own line, and the report's Calendar address. */
  qualifiers?: { sentences: readonly string[]; calendarHref: string };
};

/** Fixed height in px of one run's line; the page measures a runs row as this times the run count plus padding. */
export const RUN_LINE_HEIGHT = 32;

/** The full-row list of an expanded issuer's runs, each with its Changes and Deliverables links. */
export function RunsPart({
  runs,
  runSector,
  signal,
  coverageHref,
  qualifiers,
}: RunsPartProps): ReactElement {
  const base = useId();
  return (
    <>
      {(signal || Boolean(coverageHref)) && (
        <div className="flex min-h-8 flex-wrap items-center gap-x-4">
          {Boolean(coverageHref) && (
            <a href={coverageHref} className={LINK}>
              <span data-text>View in Coverage</span>
            </a>
          )}
          {signal && (
            <a href={signal.href} className={LINK}>
              <span data-text>Discuss in Signal</span>{" "}
              <span className="sr-only">{`for ${signal.issuer}`}</span>
            </a>
          )}
        </div>
      )}
      {qualifiers?.sentences.map((sentence) => (
        <p
          key={sentence}
          data-qualifier
          className="flex min-h-8 flex-wrap items-center gap-x-2 text-small text-text-small-strong"
        >
          {sentence}
          {sentence === UNPLACED && (
            <a href={qualifiers.calendarHref} className={LINK}>
              <span data-text>Open its Calendar</span>
            </a>
          )}
        </p>
      ))}
      {runSector !== undefined && (
        <p className="flex min-h-8 items-center text-small text-text-small-strong">
          {`Run sector: ${runSector}`}
        </p>
      )}
      <ul className="flex flex-col">
        {runs.map((run, index) => {
          const labelId = `${base}-${String(index)}`;
          return (
            <li key={run.id} className="flex h-8 items-center gap-4">
              <span id={labelId} className="text-text-small-strong">
                {run.label}
              </span>
              {run.changesHref !== undefined && (
                <a href={run.changesHref} aria-describedby={labelId} className={LINK}>
                  Changes
                </a>
              )}
              {run.deliverablesHref !== undefined && (
                <a href={run.deliverablesHref} aria-describedby={labelId} className={LINK}>
                  Deliverables
                </a>
              )}
              {run.mark}
            </li>
          );
        })}
      </ul>
    </>
  );
}
