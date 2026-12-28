import { useEffect, useRef, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Skeleton } from "@/components/gap/Skeleton";
import { StatsStrip } from "@/components/kit/StatsStrip";
import { ToggleChips } from "@/components/kit/ToggleChips";
import { getActivity, pathwayName, RequestError } from "../../connected/api";
import type { Activity } from "../../connected/api";
import { runPath } from "../../connected/runActivityParts";
import { TextLink } from "../../run/TextLink";
import AdminTabFrame from "../AdminTabFrame";
import { getOperationsAnalytics } from "./analyticsApi";
import type { OperationsAnalytics } from "./analyticsApi";

const TIMEFRAMES = [
  { value: "0", label: "All time" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
] as const;
type Timeframe = (typeof TIMEFRAMES)[number]["value"];
const DAY_MS = 86_400_000;
const NUMBER = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });
const NOT_RECORDED = "Not recorded";
const CONTROL =
  "inline-flex min-h-8 min-w-8 items-center rounded-ds-sm px-3 text-small font-medium outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2 aria-disabled:cursor-not-allowed";
const SECTION_TITLE = "text-body font-semibold text-text-primary";
const MUTED = "max-w-[74ch] text-small text-text-secondary";

type ReadState<T> =
  | { status: "idle" | "loading" }
  | { status: "ready"; data: T }
  | { status: "error"; error: unknown };

function useOnDemand<T>() {
  const [state, setState] = useState<ReadState<T>>({ status: "idle" });
  const active = useRef<AbortController | null>(null);
  useEffect(
    () => () => {
      active.current?.abort();
    },
    [],
  );

  function load(read: (signal: AbortSignal) => Promise<T>) {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setState({ status: "loading" });
    void read(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ status: "ready", data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ status: "error", error });
      },
    );
  }

  return [state, load] as const;
}

function analyticsError(error: unknown) {
  if (error instanceof RequestError) {
    if (error.status === 401 || error.status === 403) {
      return "Analytics requires an authenticated admin account.";
    }
    if (error.status === 404 || error.status === 501) {
      return "Analytics is unavailable on this service.";
    }
  }
  return "Analytics could not be loaded.";
}

function hasMetrics(data: OperationsAnalytics) {
  return (
    data.turnaround.overall.count > 0 ||
    data.research_note_adoption_count > 0 ||
    data.human_model_agreement.count > 0 ||
    [
      ...Object.values(data.failures_by_status),
      ...Object.values(data.trust_mix),
      data.blank_proposal_causes,
    ].some((counts) => Object.keys(counts).length > 0)
  );
}

function duration(ms: number | null) {
  if (ms === null) return null;
  const withinHour = ms % 3_600_000;
  const hours = (ms - withinHour) / 3_600_000;
  const minutes = Math.floor(withinHour / 60_000);
  const seconds = (withinHour % 60_000) / 1_000;
  return [
    hours > 0 ? `${NUMBER.format(hours)} h` : "",
    hours > 0 || minutes > 0 ? `${NUMBER.format(minutes)} min` : "",
    `${NUMBER.format(seconds)} s`,
  ]
    .filter(Boolean)
    .join(" ");
}

function sentenceLabel(key: string) {
  const words = key.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function Loading({ label, lines }: { label: string; lines: number }) {
  return (
    <div className="grid gap-2" role="status">
      <p className={MUTED}>{label}</p>
      <Skeleton lines={lines} />
    </div>
  );
}

function FailureCounts({ failures }: { failures: OperationsAnalytics["failures_by_status"] }) {
  const statuses = [...new Set([...Object.keys(failures.run), ...Object.keys(failures.module)])];
  const cell = "px-3 py-2 text-end tabular-nums wrap-anywhere";
  return (
    <section className="grid content-start gap-2">
      <h3 className={SECTION_TITLE}>Run and module failures</h3>
      {statuses.length === 0 ? (
        <p className={MUTED}>No run or module failures recorded.</p>
      ) : (
        <div className="overflow-hidden rounded-ds-sm border border-border-hairline">
          <table className="w-full table-fixed text-small text-text-primary">
            <caption className="sr-only">Run and module failures by status</caption>
            <thead className="bg-surface-subtle">
              <tr>
                <th className="w-1/2 px-3 py-2 text-start" scope="col">
                  Status
                </th>
                <th className={cell} scope="col">
                  Runs
                </th>
                <th className={cell} scope="col">
                  Modules
                </th>
              </tr>
            </thead>
            <tbody>
              {statuses.sort().map((status) => (
                <tr key={status} className="border-t border-border-hairline">
                  <th className="px-3 py-2 text-start font-medium wrap-anywhere" scope="row">
                    {sentenceLabel(status)}
                  </th>
                  <td className={cell}>{NUMBER.format(failures.run[status] ?? 0)}</td>
                  <td className={cell}>{NUMBER.format(failures.module[status] ?? 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function TrustAxis({ label, counts }: { label: string; counts: Record<string, number> }) {
  const bands = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  const total = bands.reduce((sum, [, count]) => sum + count, 0);
  return (
    <div className="min-w-0">
      <h4 className={SECTION_TITLE}>{label}</h4>
      {total === 0 ? (
        <p className={MUTED}>No assessments recorded.</p>
      ) : (
        <ul className="mt-2 grid gap-2 text-small text-text-primary">
          {bands.map(([band, count]) => (
            <li key={band} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
              <span className="wrap-anywhere text-text-secondary">{band}</span>
              <span className="text-end tabular-nums">{NUMBER.format(count)}</span>
              <div aria-hidden="true" className="col-span-2 h-1 bg-surface-selected">
                <div
                  className="h-full bg-action"
                  style={{ width: `${String((count / total) * 100)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function AnalyticsSummary({ data }: { data: OperationsAnalytics }) {
  if (!hasMetrics(data)) {
    return (
      <p className={MUTED} role="status">
        No analytics metrics recorded for this timeframe.
      </p>
    );
  }
  const { overall } = data.turnaround;
  const { evidence, grounding, readiness } = data.trust_mix;
  const { agrees, differs, count } = data.human_model_agreement;
  const causes = Object.entries(data.blank_proposal_causes).sort((a, b) => b[1] - a[1]);
  const noteMetrics = [
    ["Notes created", data.research_note_adoption_count],
    ["Comparisons recorded", count],
    ["Agrees with model", agrees],
    ["Differs from model", differs],
  ] as const;
  return (
    <div className="grid gap-4">
      <p className="sr-only" role="status">
        Analytics loaded.
      </p>
      <section className="grid gap-2">
        <h3 className={SECTION_TITLE}>Run turnaround</h3>
        <StatsStrip
          label="Run turnaround"
          stats={[
            { label: "Runs timed", value: NUMBER.format(overall.count) },
            { label: "Median (p50)", value: duration(overall.p50_ms), gap: NOT_RECORDED },
            { label: "95th percentile (p95)", value: duration(overall.p95_ms), gap: NOT_RECORDED },
          ]}
        />
      </section>
      <section className="@container grid gap-3 rounded-ds-md border border-border-hairline p-4">
        <h3 className={SECTION_TITLE}>Trust mix</h3>
        <div className="grid gap-4 @lg:grid-cols-3">
          <TrustAxis label="Evidence" counts={evidence} />
          <TrustAxis label="Grounding" counts={grounding} />
          <TrustAxis label="Readiness" counts={readiness} />
        </div>
      </section>
      <div className="@container">
        <div className="grid gap-4 @2xl:grid-cols-2">
          <FailureCounts failures={data.failures_by_status} />
          <section className="grid content-start gap-2">
            <h3 className={SECTION_TITLE}>Blank proposal causes</h3>
            {causes.length === 0 ? (
              <p className={MUTED}>No blank proposal causes recorded.</p>
            ) : (
              <dl className="divide-y divide-border-hairline text-small">
                {causes.map(([cause, total]) => (
                  <div key={cause} className="flex items-baseline justify-between gap-3 py-2">
                    <dt className="wrap-anywhere text-text-secondary">{sentenceLabel(cause)}</dt>
                    <dd className="text-text-primary tabular-nums">{NUMBER.format(total)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        </div>
      </div>
      <section className="grid gap-2 border-t border-border-hairline pt-4">
        <h3 className={SECTION_TITLE}>Research Notes and model agreement</h3>
        <dl className="flex flex-wrap gap-x-8 gap-y-3">
          {noteMetrics.map(([label, value]) => (
            <div key={label}>
              <dt className="text-small text-text-secondary">{label}</dt>
              <dd className="text-h3 text-text-primary tabular-nums">{NUMBER.format(value)}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}

function StuckRunList({ activity }: { activity: Activity }) {
  const stalled = activity.runs.filter((run) => run.status === "running" && run.stalled);
  const unreadable = activity.unreadable ?? 0;
  return (
    <>
      {stalled.length === 0 ? (
        <p className={MUTED} role="status">
          No readable runs are flagged as stalled.
        </p>
      ) : (
        <ul className="divide-y divide-border-hairline">
          {stalled.map((run) => (
            <li key={run.id} className="flex flex-wrap items-center justify-between gap-x-4 py-1">
              <TextLink href={runPath(run)} className="min-h-8 min-w-8 items-center">
                {run.issuer_name || "Issuer not named"}
              </TextLink>
              <span className={MUTED}>{pathwayName(run.pathway)} · Flagged as stalled</span>
            </li>
          ))}
        </ul>
      )}
      {unreadable > 0 ? (
        <p className={`${MUTED} tabular-nums`}>
          Unreadable run records: {NUMBER.format(unreadable)}
        </p>
      ) : null}
    </>
  );
}

function StuckRuns() {
  const [activity, load] = useOnDemand<Activity>();
  const loading = activity.status === "loading";
  return (
    <section className="grid gap-2 border-t border-border-hairline pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className={SECTION_TITLE}>Stuck runs</h3>
        <button
          type="button"
          className={`${CONTROL} border border-border-control bg-surface-card text-text-primary hover:bg-surface-subtle`}
          aria-disabled={loading}
          onClick={() => {
            if (!loading) load(getActivity);
          }}
        >
          {activity.status === "error" ? "Retry run status" : "Check live run status"}
        </button>
      </div>
      <p className={MUTED}>Run cancellation is unavailable in this tab.</p>
      {activity.status === "loading" ? <Loading label="Checking run status…" lines={2} /> : null}
      {activity.status === "error" ? (
        <Alert tone="error" title="Current run status could not be loaded." />
      ) : null}
      {activity.status === "ready" ? <StuckRunList activity={activity.data} /> : null}
    </section>
  );
}

export default function AnalyticsTab() {
  const [timeframe, setTimeframe] = useState<Timeframe>("0");
  const [analytics, load] = useOnDemand<OperationsAnalytics>();
  const { status } = analytics;
  const loading = status === "loading";

  function loadTimeframe(value: Timeframe) {
    const days = Number(value);
    const since = days === 0 ? undefined : new Date(Date.now() - days * DAY_MS).toISOString();
    load((signal) => getOperationsAnalytics(signal, since));
  }

  const action = status === "idle" ? "Load analytics" : status === "error" ? "Retry" : "Refresh";
  return (
    <AdminTabFrame
      title="Operations and quality analytics"
      description="Review run turnaround, analytical quality, and Research Note adoption."
    >
      <div className="flex flex-wrap items-center gap-3">
        <ToggleChips
          label="Timeframe"
          options={TIMEFRAMES}
          value={timeframe}
          onChange={(next) => {
            setTimeframe(next);
            loadTimeframe(next);
          }}
        />
        <button
          type="button"
          className={`${CONTROL} bg-action text-text-on-action hover:bg-action-hover aria-disabled:bg-action-disabled aria-disabled:text-text-disabled`}
          aria-disabled={loading}
          onClick={() => {
            if (!loading) loadTimeframe(timeframe);
          }}
        >
          {action}
        </button>
      </div>
      {loading ? <Loading label="Loading analytics…" lines={3} /> : null}
      {status === "error" ? <Alert tone="error" title={analyticsError(analytics.error)} /> : null}
      {status === "ready" ? <AnalyticsSummary data={analytics.data} /> : null}
      <StuckRuns />
    </AdminTabFrame>
  );
}
