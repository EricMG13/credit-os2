import type { ReactNode } from "react";
import { Badge } from "@/components/base/badges/badges";
import { StatusBadge } from "@/components/status/StatusBadge";
import { StatusShape } from "@/components/status/shapes";
import { cx } from "@/utils/cx";
import { TextLink, textLinkClass } from "../run/TextLink";
import {
  moduleName,
  pathwayName,
  serviceText,
  type ConnectedModuleState,
  type EndedRun,
  type LiveRun,
} from "./api";
import { Figure, Tile } from "./report/overview/Tile";
import { finishedFigure, shortAsOfDate, stamp } from "./runFigures";
import { Meter } from "./runMeter";

export type LiveRunWithResume = LiveRun & { resumed_from?: string };
export type EndedRunWithResume = EndedRun & {
  resumable?: boolean;
  active_resume?: string;
  resumed_from?: string;
};

export type CompletedReport = {
  id: string;
  issuer: string;
  asOf: string;
  pathway: string;
  not_assessable?: string[];
  delivered_with_gaps?: string[];
};

/** Best-effort read of published reports; returns null on 404/failure so /runs and Notifications stay fail-open. */
export async function readCompletedReports(signal: AbortSignal): Promise<CompletedReport[] | null> {
  try {
    const response = await fetch("/connected/reports", { signal });
    if (!response.ok)
      throw new Error(`Completed reports returned HTTP ${String(response.status)}.`);
    const payload: unknown = await response.json();
    if (
      typeof payload !== "object" ||
      payload === null ||
      !Array.isArray((payload as { reports?: unknown }).reports)
    ) {
      throw new Error("The completed reports response has no report list.");
    }
    const reports = (payload as { reports: unknown[] }).reports;
    const rows = reports.filter(
      (entry): entry is CompletedReport =>
        typeof entry === "object" &&
        entry !== null &&
        typeof (entry as CompletedReport).id === "string" &&
        typeof (entry as CompletedReport).issuer === "string" &&
        typeof (entry as CompletedReport).asOf === "string" &&
        typeof (entry as CompletedReport).pathway === "string",
    );
    if (rows.length !== reports.length)
      throw new Error("A completed report entry could not be read.");
    return rows.sort((a, b) => b.id.localeCompare(a.id));
  } catch (error) {
    if (signal.aborted) return null;
    // Intentional fail-open: log so failures are observable while keeping live runs visible.
    console.warn("Could not load completed reports:", error);
    return null;
  }
}

const ENDED = {
  failed: "Failed",
  capped: "Capped",
  rejected: "Rejected",
  interrupted: "Interrupted",
} as const satisfies Record<EndedRun["status"], string>;

const ROW =
  "grid min-w-0 gap-x-4 gap-y-2 border-t border-border-hairline py-3 first:border-t-0 first:pt-0 last:pb-0";

export const runPath = (run: { id: string }) => `/run/${encodeURIComponent(run.id)}`;
const fileCount = (run: LiveRun) =>
  run.files > 0 && `${String(run.files)} source file${run.files === 1 ? "" : "s"}`;
const texts = (...parts: (string | false)[]) =>
  parts.filter((part): part is string => Boolean(part));
/** Why a run is not moving, and the name warning: the row and the waiting row both say them. */
const notes = (run: LiveRun) =>
  texts(
    serviceText(run.reason, run.pathway),
    run.name_differs && "Issuer name differs from earlier runs",
  );

/** The only way into a run: 32px tall, 44px on a phone, and a name that breaks only between words. */
function RunIssuerLink({ run }: { run: Pick<LiveRun, "id" | "issuer_name"> }) {
  return (
    <TextLink
      href={runPath(run)}
      className="min-h-8 items-center whitespace-normal wrap-break-word max-[480px]:min-h-11"
    >
      {run.issuer_name || "Issuer not named"}
    </TextLink>
  );
}

/** A group of runs: one tile with its count in the heading and the rows as a list. */
export function RunGroup({
  title,
  group,
  count,
  intro,
  children,
}: {
  title: string;
  group: LiveRun["status"] | "ended" | "completed";
  count: number;
  intro?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div data-run-group={group} className="min-w-0">
      <Tile span={12} label={title} className="cs-ops-card">
        <h2 className="flex items-baseline gap-2 text-h4 font-medium text-text-primary">
          {title}
          <Figure className="text-small text-text-tertiary">{String(count)}</Figure>
        </h2>
        {intro}
        <ul>{children}</ul>
      </Tile>
    </div>
  );
}

/** Every module the run is on now, as its record states it; the report's own row is its delivery. */
export function nowRunning(run: Pick<LiveRun, "modules" | "pathway">) {
  const names = run.modules
    .filter(([, state]: [string, ConnectedModuleState]) => state === "running")
    .map(([code]) => (code === "Report" ? "Report delivery" : moduleName(code, run.pathway)));
  return names.length === 0 ? null : names.join(", ");
}

/** A run in flight as one compact row: who, what state, how far, and where it is now. */
export function RunningRow({ run }: { run: LiveRunWithResume }) {
  const { bar } = finishedFigure(run);
  const now = nowRunning(run);
  const line = texts(
    run.submitted_by && `submitted by ${run.submitted_by}`,
    run.started_at && `started ${stamp(run.started_at)}`,
  ).join(" · ");
  const foot = texts(fileCount(run), ...notes(run));
  return (
    <li
      data-run-path={runPath(run)}
      className={`${ROW} md:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1.3fr)] md:items-center`}
    >
      <div className="min-w-0">
        <h3 className="text-body font-medium text-balance">
          <RunIssuerLink run={run} />
        </h3>
        {line && <p className="text-caption text-text-tertiary tabular-nums">{line}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge set="Run states" state="Running" live />
        <Badge color="gray">{pathwayName(run.pathway)}</Badge>
        {run.resumed_from && <Badge color="brand">Resumed</Badge>}
        {run.stalled && (
          <Badge color="warning" className="gap-1.5 pl-2" icon={<StatusShape shape="triangle" />}>
            No activity in the last hour
          </Badge>
        )}
      </div>
      <div className="flex min-w-0 flex-col gap-1.5">
        {bar ? (
          <div className="flex items-center gap-3">
            <span className="flex-none whitespace-nowrap">
              <Figure className="text-body font-medium">{`${String(bar.value)} of ${String(bar.max)}`}</Figure>
              <span className="text-small text-text-tertiary"> modules</span>
            </span>
            <Meter value={bar.value} max={bar.max} name={bar.label} className="flex-1" />
          </div>
        ) : (
          <span className="gap-hatch w-fit rounded-ds-sm border border-dashed border-border-gap px-2 py-1 text-small text-gap-text">
            No analytical modules listed
          </span>
        )}
        {now && <p className="text-small text-text-secondary">{`Now: ${now}`}</p>}
      </div>
      {foot.length > 0 && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-small text-text-secondary md:col-span-3">
          {foot.map((text) => (
            <span key={text} className="min-w-0 wrap-anywhere">
              {text}
            </span>
          ))}
        </p>
      )}
    </li>
  );
}

/** A run waiting for a slot: who, what pathway, and why it waits. */
export function WaitingRow({ run, held }: { run: LiveRunWithResume; held: string }) {
  const lines = texts(
    texts(run.submitted_by && `submitted by ${run.submitted_by}`, fileCount(run)).join(" · "),
    // The list states the service's held reason once, above its rows: a row repeats only its own.
    ...notes(run).filter((note) => !held || note !== serviceText(held)),
    !run.reason && !held && "Waiting for an available run slot.",
  );
  return (
    <li
      data-run-path={runPath(run)}
      className={`${ROW} md:grid-cols-[minmax(0,1.5fr)_minmax(0,2.3fr)] md:items-center`}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
        <RunIssuerLink run={run} />
        <Badge color="gray">{pathwayName(run.pathway)}</Badge>
        {run.resumed_from && <Badge color="brand">Resumed</Badge>}
      </div>
      <div className="grid gap-0.5">
        {lines.map((text) => (
          <span key={text} className="text-small text-text-secondary wrap-anywhere">
            {text}
          </span>
        ))}
      </div>
    </li>
  );
}

/** A run that stopped without a report: its state, when, and the reason in words on the row. */
export function EndedRow({ run, canPrepare }: { run: EndedRunWithResume; canPrepare: boolean }) {
  const reason = (
    <p className="reading-copy max-w-prose text-small text-text-secondary wrap-anywhere">
      {serviceText(run.reason, run.pathway) || "The run record gives no reason."}
    </p>
  );
  const showActions = Boolean(run.active_resume || (run.resumable && canPrepare));
  return (
    <li
      data-run-path={runPath(run)}
      className={`${ROW} md:grid-cols-[minmax(0,1.5fr)_minmax(0,3fr)] md:items-start`}
    >
      <div className="flex min-w-0 flex-col gap-1">
        <RunIssuerLink run={run} />
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <StatusBadge set="Run states" state={ENDED[run.status]} />
          <Badge color="gray">{pathwayName(run.pathway)}</Badge>
          {run.resumed_from && <Badge color="brand">Resumed</Badge>}
          <span className="text-caption text-text-tertiary">
            {run.ended_at ? (
              <>
                Ended <time className="tabular-nums">{stamp(run.ended_at)}</time>
              </>
            ) : (
              "Ended: not recorded"
            )}
          </span>
        </div>
      </div>
      {showActions ? (
        <div className="flex min-w-0 flex-col gap-1.5">
          {reason}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {run.active_resume ? (
              <TextLink
                key={`active-${run.active_resume}`}
                href={`/run/${encodeURIComponent(run.active_resume)}`}
                className="min-h-8 items-center max-[480px]:min-h-11"
              >
                Open resumed run
              </TextLink>
            ) : (
              <TextLink
                key="resume"
                href={`/run/${encodeURIComponent(run.id)}?resume=1`}
                className="min-h-8 items-center font-medium max-[480px]:min-h-11"
              >
                Resume stopped run
              </TextLink>
            )}
            {canPrepare && (
              <TextLink
                href={`/start?from=${encodeURIComponent(run.id)}`}
                className="min-h-8 items-center font-normal text-text-secondary max-[480px]:min-h-11"
              >
                Start new run from these files
              </TextLink>
            )}
          </div>
        </div>
      ) : (
        reason
      )}
    </li>
  );
}

/** A completed run with a published report: issuer report link, assessment status, pathway and run details. */
export function CompletedRow({ report }: { report: CompletedReport }) {
  const blockedCount = report.not_assessable?.length ?? 0;
  const gapCount = report.delivered_with_gaps?.length ?? 0;
  const hasGaps = blockedCount > 0 || gapCount > 0;
  const summaryNotes = [
    blockedCount > 0
      ? blockedCount === 1
        ? "1 module marked not assessable"
        : `${String(blockedCount)} modules marked not assessable`
      : null,
    gapCount > 0
      ? gapCount === 1
        ? "1 module delivered with gaps"
        : `${String(gapCount)} modules delivered with gaps`
      : null,
  ].filter((line): line is string => line !== null);
  return (
    <li
      data-run-path={runPath(report)}
      className={`${ROW} grid-cols-2 items-start md:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))_auto]`}
    >
      <div className="col-span-2 flex min-w-0 flex-col gap-1 md:col-span-1">
        <TextLink
          href={`/report/${encodeURIComponent(report.id)}`}
          className="min-h-8 items-center whitespace-normal wrap-break-word max-[480px]:min-h-11"
        >
          {report.issuer || "Issuer not named"}
        </TextLink>
        {summaryNotes.length > 0 && (
          <p className="reading-copy max-w-prose text-caption text-text-small-strong">
            {`${summaryNotes.join("; ")}.`}
          </p>
        )}
      </div>
      <div className="flex min-h-8 min-w-0 items-center">
        <StatusBadge
          set="Module state"
          state={hasGaps ? "Delivered with gaps" : "Delivered"}
          className="max-w-full whitespace-normal"
        />
      </div>
      <span className="flex min-h-8 min-w-0 items-center text-small wrap-anywhere text-text-small-strong">
        {pathwayName(report.pathway)}
      </span>
      <div className="flex min-h-8 min-w-0 items-center">
        {report.asOf && (
          <span className="text-caption wrap-anywhere text-text-small-strong">
            As of{" "}
            <time className="tabular-nums" dateTime={report.asOf}>
              {shortAsOfDate(report.asOf)}
            </time>
          </span>
        )}
      </div>
      <a
        href={runPath(report)}
        className={cx(
          textLinkClass(),
          "min-h-8 items-center gap-1.5 justify-self-start font-medium text-pastel-blue-ink whitespace-nowrap max-[480px]:min-h-11 md:justify-self-end",
        )}
      >
        <span data-text>Run details</span>
        <span aria-hidden="true">→</span>
      </a>
    </li>
  );
}
