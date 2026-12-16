import { useEffect, useState } from "react";
import { Alert } from "@/components/alert/Alert";
import { Button } from "@/components/base/buttons/button";
import { Badge } from "@/components/base/badges/badges";
import { Pipeline, PipelineKey } from "@/components/pipeline";
import { StatusBadge } from "@/components/status/StatusBadge";
import { Skeleton } from "@/components/gap/Skeleton";
import { PageHeader } from "../../shell/PageHeader";
import { Feed } from "../run/activity/Feed";
import { TextLink } from "../run/TextLink";
import {
  getReport,
  getRun,
  isPendingReport,
  moduleName,
  pathwayName,
  RequestError,
  serviceText,
  type Mode,
  type RunStatus,
} from "./api";
import { useShowCosts } from "./costVisibility";
import { Breadcrumb } from "./layout";
import { Bento, Figure, GapNote, Tile, Well } from "./report/overview/Tile";
import {
  HEADER_BLOCK,
  HEADER_GRID,
  ElapsedLine,
  pipelineStages,
  ResumeApprovalModal,
  ResumedNotice,
  SPEND_BLOCK,
  SpendBlock,
  stoppedAt,
  useCanPrepare,
  type ResumeAccepted,
  type RunWithResume,
} from "./runProgressParts";
import { Meter } from "./runMeter";
import {
  shortAsOfDate,
  elapsedFigure,
  feedLines,
  finishedFigure,
  moduleSteps,
  spendFigure,
  spendParts,
} from "./runFigures";
import { asSentence, isUnreachable } from "./useResource";

const WORDS = {
  queued: "Queued",
  running: "Running",
  finished: "Finished",
  failed: "Failed",
  capped: "Capped",
  rejected: "Rejected",
  interrupted: "Interrupted",
} as const satisfies Record<RunStatus, string>;
const RESTARTABLE: readonly RunStatus[] = ["failed", "capped", "rejected", "interrupted"];

const POLL_MS = 2000;
/** How often an ended run that can be resumed, and is not yet, is read again (E-RN-03). */
const RESUME_WATCH_MS = 30_000;
/** How long a finished run's report may be missing before the page says none was published. */
const REPORT_WAIT_MS = 10_000;

/** How a read of the run, or of its report, failed. */
type Problem = "missing" | "unreachable" | "failed";
/** A finished run's report: not there yet, there, not there after the wait, or unreadable. */
type ReportState = "pending" | "ready" | "absent" | "unreachable" | "failed";

/** A reason as a sentence: the service's words, closed with a full stop where it left none. */
function sentence(text: string) {
  const trimmed = text.trim();
  return /[.!?…]$/u.test(trimmed) ? trimmed : `${trimmed}.`;
}

/** The clock time of a service timestamp ("11:46:38"); nothing for any other text. */
function clockOf(at: string | null | undefined) {
  return at && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/u.test(at) ? at.slice(11, 19) : undefined;
}

function problemOf(failure: unknown): Problem {
  if (failure instanceof RequestError && failure.status === 404) return "missing";
  return isUnreachable(failure) ? "unreachable" : "failed";
}

const UNREACHABLE = "The service cannot be reached";
const RUN_PROBLEMS = {
  missing: {
    tone: "warning",
    title: "This run was not found",
    text: "The service has no run at this address. Check the address, or find the run in Run activity.",
  },
  unreachable: {
    tone: "error",
    title: UNREACHABLE,
    text: "This page keeps trying and updates when the service answers.",
  },
  failed: {
    tone: "error",
    title: "The run could not be loaded",
    text: "This page retries automatically. You can also retry now.",
  },
} as const;
const REPORT_PROBLEMS = {
  absent: {
    tone: "warning",
    title: "No report was published for this run",
    text: "The run finished, but the service has no published report for it.",
  },
  unreachable: {
    tone: "error",
    title: UNREACHABLE,
    text: "Check that the Credit OS service is running, then check for the report again.",
  },
  failed: {
    tone: "error",
    title: "The report could not be loaded",
    text: "Check for the report again.",
  },
} as const;

type RunProblemInfo = (typeof RUN_PROBLEMS)[Problem];
type ReportProblemInfo = (typeof REPORT_PROBLEMS)[Exclude<ReportState, "pending" | "ready">];

function notAssessableOf(run: RunWithResume): string[] {
  return (run.module_outputs ?? [])
    .filter((output) => output.assessment === "not-assessable")
    .map((output) => output.module);
}

function failureWhy(found: Problem, failure: unknown): string {
  return found === "failed" && failure instanceof RequestError ? asSentence(failure.message) : "";
}

function useRunPolling(id: string) {
  const [run, setRun] = useState<RunWithResume>();
  // Reading the run and reading its report fail apart, so one poll never clears the other's
  // alert: an alert that is removed and inserted again is announced again.
  const [problem, setProblem] = useState<Problem>();
  // The service's own sentence for an HTTP error reply, shown before the page's retry note.
  const [why, setWhy] = useState("");
  const [report, setReport] = useState<ReportState>("pending");
  const [notAssessable, setNotAssessable] = useState<string[]>([]);
  // Counts of presses of "Try again" (the run) and "Check for report" (the report); each restarts the poll.
  const [retries, setRetries] = useState(0);
  const [rechecks, setRechecks] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // Pressing "Check for report" asks once and is answered at once; only the first look waits.
    let finishedAt: number | undefined = rechecks > 0 ? 0 : undefined;
    const cancelled = () => signal.aborted;
    const waitOver = () => Date.now() - (finishedAt ?? Date.now()) >= REPORT_WAIT_MS;
    // A hidden tab does not read; it asks again when the tab is shown.
    let waitingForTab = false;
    const onVisibility = () => {
      if (waitingForTab && document.visibilityState !== "hidden") {
        waitingForTab = false;
        void poll();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    // Every re-read waits its turn. With `pauseHidden`, a tab hidden by then reads once when it is
    // shown; without it the read goes ahead (a running run keeps updating in a background tab, RN-028).
    function readAfter(ms: number, pauseHidden: boolean) {
      if (cancelled()) return;
      timer = setTimeout(() => {
        if (pauseHidden && document.visibilityState === "hidden") waitingForTab = true;
        else void poll();
      }, ms);
    }
    const watchForResume = () => {
      readAfter(RESUME_WATCH_MS, true);
    };
    // The poll of a live run and of a report still being written reads whatever the visibility.
    const schedule = () => {
      readAfter(POLL_MS, false);
    };
    // The retry of a failed read waits for a visible tab only when the last good read was an ended
    // run (the resumable watch). After a live or report-pending read the retry goes ahead whatever
    // the visibility (RN-028); before any good read it still waits (E-RN-03, CR-4).
    let lastReadLive = false;
    const retry = () => {
      readAfter(POLL_MS, !lastReadLive);
    };
    async function reportState(giveUp: boolean): Promise<ReportState> {
      try {
        const publication = await getReport(id, signal);
        if (!cancelled())
          setNotAssessable((current) => [
            ...new Set([...current, ...(publication.not_assessable ?? [])]),
          ]);
        return "ready";
      } catch (failure) {
        if (isPendingReport(failure)) return giveUp ? "absent" : "pending";
        return isUnreachable(failure) ? "unreachable" : "failed";
      }
    }
    async function poll() {
      try {
        const next = await getRun(id, signal);
        if (cancelled()) return;
        setRun(next);
        setNotAssessable(notAssessableOf(next));
        setProblem(undefined);
        setWhy("");
        lastReadLive =
          next.status === "queued" || next.status === "running" || next.status === "finished";
        if (next.status === "queued" || next.status === "running") {
          schedule();
        } else if (RESTARTABLE.includes(next.status)) {
          // Another session may resume this run: keep reading until it is resumed.
          const { resumable, active_resume }: RunWithResume = next;
          if (resumable && !active_resume) watchForResume();
        } else if (next.status === "finished") {
          finishedAt ??= Date.now();
          // Decided once per look: the same answer chooses the state and whether to look again.
          const giveUp = waitOver();
          const state = await reportState(giveUp);
          if (cancelled()) return;
          setReport(state);
          if (state !== "ready" && state !== "absent" && !giveUp) schedule();
        }
      } catch (failure) {
        if (cancelled()) return;
        const found = problemOf(failure);
        setProblem(found);
        setWhy(failureWhy(found, failure));
        if (found !== "missing") retry();
      }
    }
    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [id, retries, rechecks]);

  // The alert stays until the new answer arrives, so the button that was pressed keeps its place.
  const tryAgain = () => {
    setRetries((count) => count + 1);
  };
  const checkAgain = () => {
    setRechecks((count) => count + 1);
  };

  return { run, problem, why, report, notAssessable, tryAgain, checkAgain };
}

function useResumeModal(
  id: string,
  initialResume: boolean | undefined,
  canPrepare: boolean,
  run: RunWithResume | undefined,
  onNavigate?: (path: string) => void,
) {
  const wantsResume =
    initialResume ??
    (typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("resume") === "1");
  const navigate =
    onNavigate ??
    ((path: string) => {
      window.location.assign(path);
    });
  const [dismissedForId, setDismissedForId] = useState<string | null>(null);
  const [manualOpenForId, setManualOpenForId] = useState<string | null>(null);
  const autoOpen = Boolean(
    wantsResume && canPrepare && run?.resumable && !run.active_resume && dismissedForId !== id,
  );
  const resumeOpen = manualOpenForId === id || autoOpen;
  const openManual = () => {
    setManualOpenForId(id);
  };
  const closeModal = () => {
    setManualOpenForId(null);
    setDismissedForId(id);
  };
  const handleApproved = (accepted: ResumeAccepted) => {
    setManualOpenForId(null);
    setDismissedForId(id);
    navigate(`/run/${encodeURIComponent(accepted.run)}`);
  };
  return { resumeOpen, openManual, closeModal, handleApproved };
}

function assessmentGapsOf(run: RunWithResume, notAssessable: readonly string[]) {
  return run.modules
    .filter(
      ([code, state]) =>
        code !== "Report" &&
        code !== "CP-MODEL" &&
        state === "done" &&
        !notAssessable.includes(code) &&
        !(run.module_outputs ?? []).some(
          (output) => output.module === code && output.assessment !== null,
        ),
    )
    .map(([code]) => moduleName(code, run.pathway));
}

function derivePipelineStages(run: RunWithResume, steps: ReturnType<typeof moduleSteps>) {
  // Only the module the checks stopped a failed run at carries a detail: the graph marks it as the failure.
  return pipelineStages(run.modules, steps, run.module_outputs, run.retained_modules).map(
    (stage) => ({
      ...stage,
      nodes: stage.nodes.map((node) =>
        run.status === "failed" && node.detail !== undefined ? { ...node, stopped: true } : node,
      ),
    }),
  );
}

function reportProblemOf(
  run: RunWithResume | undefined,
  report: ReportState,
): ReportProblemInfo | undefined {
  return run?.status === "finished" && report !== "pending" && report !== "ready"
    ? REPORT_PROBLEMS[report]
    : undefined;
}

function deriveRunView(
  run: RunWithResume | undefined,
  problem: Problem | undefined,
  report: ReportState,
  canPrepare: boolean,
  notAssessable: readonly string[],
) {
  const restartable = Boolean(run && RESTARTABLE.includes(run.status));
  const live = Boolean(run && (run.status === "queued" || run.status === "running"));
  const lines = run ? feedLines(run) : [];
  // The report's own row is its delivery, not a module: `moduleName` keeps its name as written.
  const steps = run ? moduleSteps(run, live, notAssessable) : [];
  const assessmentGaps = run ? assessmentGapsOf(run, notAssessable) : [];
  const runProblem = problem && RUN_PROBLEMS[problem];
  const reportProblem = reportProblemOf(run, report);
  const mayRestart = canPrepare && (restartable || report === "ready" || report === "absent");
  const stopped = restartable ? stoppedAt(steps, run?.stopped_by === "checker") : undefined;
  const finished = run ? finishedFigure(run) : undefined;
  const stages = run ? derivePipelineStages(run, steps) : [];
  // A key of one entry explains nothing the run's own state badge does not.
  const keyed =
    new Set(stages.flatMap((stage) => stage.nodes.map((node) => node.word))).size > 1 ||
    stages.some((stage) => stage.nodes.some((node) => Boolean(node.resumed)));
  const analyticalNodes = stages.flatMap((stage) =>
    stage.nodes.filter((node) => node.id !== "Report" && node.id !== "CP-MODEL"),
  );
  const assessmentParts =
    run?.module_outputs && run.module_outputs.length > 0 && analyticalNodes.length > 0
      ? [
          ["delivered", analyticalNodes.filter((node) => node.word === "Delivered").length],
          [
            "delivered with gaps",
            analyticalNodes.filter((node) => node.word === "Delivered with gaps").length,
          ],
          [
            "not assessable",
            analyticalNodes.filter((node) => node.word === "Not assessable").length,
          ],
          ["carried over", analyticalNodes.filter((node) => Boolean(node.resumed)).length],
        ]
          .filter(([, count]) => (count as number) > 0)
          .map(([label, count]) => `${String(count)} ${String(label)}`)
      : [];
  const checked = run && live ? clockOf(run.observed_at) : undefined;
  return {
    restartable,
    live,
    lines,
    assessmentParts,
    assessmentGaps,
    runProblem,
    reportProblem,
    mayRestart,
    stopped,
    finished,
    stages,
    keyed,
    checked,
  };
}

function RestartNote() {
  return (
    <span id="run-restart-note">
      Review the inputs in a new draft. The new run has its own spending cap.
    </span>
  );
}

function RunHeaderBadges({ run, mode }: { run?: RunWithResume; mode: Mode }) {
  return (
    <>
      {run && (
        <>
          <span role="status">
            <StatusBadge set="Run states" state={WORDS[run.status]} live />
          </span>
          <Badge color="brand">{pathwayName(run.pathway)}</Badge>
          {run.resumed_from && <Badge color="brand">Resumed</Badge>}
        </>
      )}
      {mode === "synthetic" && <Badge color="gray">Synthetic test</Badge>}
      {run?.as_of && (
        <Badge color="gray">
          <span>
            As of{" "}
            <time className="tabular-nums" dateTime={run.as_of}>
              {shortAsOfDate(run.as_of)}
            </time>
          </span>
        </Badge>
      )}
    </>
  );
}

function RunHeaderActions({
  id,
  report,
  showRestart,
}: {
  id: string;
  report: ReportState;
  showRestart: boolean;
}) {
  return (
    <div className="flex flex-col gap-1.5 lg:items-end">
      <div className="flex flex-wrap items-start gap-3">
        {report === "ready" && (
          <Button href={`/report/${encodeURIComponent(id)}`} className="max-md:min-h-11">
            Open report
          </Button>
        )}
        {showRestart && (
          <Button
            color="secondary"
            href={`/start?from=${encodeURIComponent(id)}`}
            aria-describedby="run-restart-note"
            className="max-md:min-h-11"
          >
            Use this run's inputs
          </Button>
        )}
      </div>
      {/* The second button's footnote, under it: never the page's opening sentence. */}
      {showRestart && (
        <p className="text-caption text-text-tertiary">
          <RestartNote />
        </p>
      )}
    </div>
  );
}

function RunProblemBanner({
  problem,
  runProblem,
  why,
  onRetry,
}: {
  problem: Problem;
  runProblem: RunProblemInfo;
  why: string;
  onRetry: () => void;
}) {
  return (
    <div className="mt-4">
      <Alert
        tone={runProblem.tone}
        title={runProblem.title}
        action={
          problem === "missing" ? (
            <TextLink href="/runs" className="min-h-8 items-center max-[480px]:min-h-11">
              Back to Run activity
            </TextLink>
          ) : (
            <Button size="sm" color="secondary" onPress={onRetry} className="max-md:min-h-11">
              Try again
            </Button>
          )
        }
      >
        {problem === "failed" && why ? `${why} ${runProblem.text}` : runProblem.text}
      </Alert>
    </div>
  );
}

function StoppedRunAlert({
  id,
  run,
  stopped,
  canPrepare,
  onOpenResume,
}: {
  id: string;
  run: RunWithResume;
  stopped: ReturnType<typeof stoppedAt>;
  canPrepare: boolean;
  onOpenResume: () => void;
}) {
  return (
    <Alert
      tone={run.status === "capped" ? "warning" : "error"}
      title="Why this run ended without a report"
      action={
        <div className="flex flex-col gap-2">
          {run.active_resume ? (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <Button
                size="sm"
                color="primary"
                href={`/run/${encodeURIComponent(run.active_resume)}`}
                className="max-md:min-h-11"
              >
                Open resumed run
              </Button>
              <span className="text-small text-text-primary">
                A resumed run for these files is already in progress.
              </span>
            </div>
          ) : (
            run.resumable &&
            canPrepare && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Button
                  size="sm"
                  color="primary"
                  onPress={onOpenResume}
                  aria-describedby="run-resume-note"
                  className="max-md:min-h-11"
                >
                  Resume stopped run
                </Button>
                <span id="run-resume-note" className="text-small text-text-primary">
                  Continue on the same source files and skip already-accepted modules without
                  re-paying.
                </span>
              </div>
            )
          )}
          {canPrepare && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <Button
                size="sm"
                color="secondary"
                href={`/start?from=${encodeURIComponent(id)}`}
                aria-describedby="run-restart-note"
                className="max-md:min-h-11"
              >
                Use this run's inputs
              </Button>
              <span className="text-small text-text-primary">
                <RestartNote />
              </span>
            </div>
          )}
        </div>
      }
    >
      {/* Why, then where, each on its own line; what to do is the notice's action. */}
      <p className="wrap-anywhere">
        {run.reason
          ? sentence(serviceText(run.reason, run.pathway))
          : "The run record gives no reason."}
      </p>
      <p className="mt-1 wrap-anywhere text-text-primary">
        {stopped.names.length > 0
          ? `Where it stopped: ${stopped.names.join(", ")}.${stopped.detail ? ` ${stopped.detail}` : ""}`
          : "Where it stopped: the run record does not say."}
      </p>
    </Alert>
  );
}

function RunStatusNotices({
  id,
  run,
  live,
  stopped,
  report,
  reportProblem,
  canPrepare,
  onOpenResume,
  onCheckReport,
}: {
  id: string;
  run: RunWithResume;
  live: boolean;
  stopped?: ReturnType<typeof stoppedAt>;
  report: ReportState;
  reportProblem?: ReportProblemInfo;
  canPrepare: boolean;
  onOpenResume: () => void;
  onCheckReport: () => void;
}) {
  return (
    <>
      {stopped ? (
        <StoppedRunAlert
          id={id}
          run={run}
          stopped={stopped}
          canPrepare={canPrepare}
          onOpenResume={onOpenResume}
        />
      ) : (
        run.reason && (
          <Alert tone="error" title="Why this run ended without a report">
            <span className="wrap-anywhere">{serviceText(run.reason, run.pathway)}</span>
          </Alert>
        )
      )}
      {live && run.held_reason && (
        <Alert tone="warning" title="Held by the service">
          <span className="wrap-anywhere">{serviceText(run.held_reason, run.pathway)}</span>
        </Alert>
      )}
      {run.status === "queued" && !run.held_reason && !run.reason && (
        <p className="reading-copy text-body text-text-secondary">
          Waiting for an available run slot.
        </p>
      )}
      {run.stalled && (
        <p className="reading-copy text-body text-text-secondary">
          No activity has been recorded in the last hour.
        </p>
      )}
      {run.status === "finished" && report === "pending" && (
        <p role="status" className="reading-copy text-body text-text-secondary">
          Waiting for the report to become available…
        </p>
      )}
      {reportProblem && (
        <Alert
          tone={reportProblem.tone}
          title={reportProblem.title}
          action={
            <Button size="sm" color="secondary" onPress={onCheckReport} className="max-md:min-h-11">
              Check for report
            </Button>
          }
        >
          {reportProblem.text}
        </Alert>
      )}
      {run.resumed_from && (
        <ResumedNotice
          resumedFrom={run.resumed_from}
          retainedModules={run.retained_modules ?? []}
          pathway={run.pathway}
        />
      )}
    </>
  );
}

function RunPipelineTile({
  run,
  live,
  finished,
  stages,
  keyed,
  checked,
  assessmentParts,
  assessmentGaps,
}: {
  run: RunWithResume;
  live: boolean;
  finished?: ReturnType<typeof finishedFigure>;
  stages: ReturnType<typeof pipelineStages>;
  keyed: boolean;
  checked?: string;
  assessmentParts: string[];
  assessmentGaps: string[];
}) {
  const showCosts = useShowCosts();
  return (
    <Tile span={12} label="Pipeline" className="cs-ops-card gap-2 p-3 sm:p-4">
      <div className={HEADER_GRID}>
        {showCosts && <SpendBlock spend={spendFigure(run)} parts={spendParts(run)} />}
        <div className={HEADER_BLOCK}>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <h2 className="text-h4 font-medium text-text-primary">Module pipeline</h2>
            {keyed && <PipelineKey stages={stages} />}
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {finished?.bar ? (
              <div className="flex min-w-[16rem] flex-1 items-center gap-3">
                <Meter
                  value={finished.bar.value}
                  max={finished.bar.max}
                  name="Modules finished"
                  valueText={finished.bar.label}
                />
                <p className="flex-none text-small text-text-secondary">
                  <Figure className="font-medium">{finished.value}</Figure> modules
                </p>
              </div>
            ) : (
              <p className="text-small text-text-tertiary">{finished?.note}</p>
            )}
            {run.status === "queued" && !run.started_at ? (
              <p className="text-small text-text-secondary">Not started</p>
            ) : (
              <ElapsedLine elapsed={elapsedFigure(run)} />
            )}
            {/* The page's heartbeat: the time of the service's latest answer, as it gave it. */}
            {checked && (
              <p className="text-small text-text-tertiary">
                Checked{" "}
                <time className="font-mono tabular-nums" dateTime={run.observed_at}>
                  {checked}
                </time>{" "}
                UTC
              </p>
            )}
          </div>
          {assessmentParts.length > 0 && (
            <p className="reading-copy max-w-prose text-caption text-text-secondary">
              Assessments: {assessmentParts.join(" · ")}.
            </p>
          )}
          {assessmentGaps.length > 0 && (
            <p className="reading-copy max-w-prose text-caption text-text-secondary">
              No assessment status is recorded for {assessmentGaps.join(", ")}.
            </p>
          )}
        </div>
      </div>
      {stages.length > 0 && (
        <Well className="p-3">
          <Pipeline
            label="Modules in this run"
            stages={stages}
            flow={live ? "running" : "none"}
            stageLevel={3}
            legend={false}
          />
        </Well>
      )}
    </Tile>
  );
}

function RunActivityTile({
  events,
  lines,
}: {
  events: RunWithResume["events"];
  lines: ReturnType<typeof feedLines>;
}) {
  return (
    <Tile span={12} label="Activity" className="cs-ops-card gap-2 p-3 sm:p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-h4 font-medium text-text-primary">What just happened</h2>
        {lines.length > 0 && (
          <p className="text-caption text-text-tertiary">Newest first · times in UTC</p>
        )}
      </div>
      {events === null && (
        <p className="text-small text-text-secondary">The activity log is unavailable.</p>
      )}
      {lines.length > 0 ? (
        <Feed lines={lines} compact />
      ) : (
        events !== null && (
          <p className="text-small text-text-secondary">No activity recorded yet.</p>
        )
      )}
    </Tile>
  );
}

function RunProgressFallback({ problem }: { problem?: Problem }) {
  const showCosts = useShowCosts();
  return (
    <div
      role="status"
      aria-label={problem ? "Run progress unknown" : "Loading run progress"}
      className="mt-4"
    >
      <Bento>
        <Tile span={12} label="Pipeline, loading" className="cs-ops-card gap-2 p-3 sm:p-4">
          <div className={HEADER_GRID}>
            {showCosts && (
              <section aria-label="Spend, loading" className={SPEND_BLOCK}>
                <Well className="border border-border-hairline p-3">
                  {problem ? <GapNote>Spend is not known.</GapNote> : <Skeleton lines={3} />}
                </Well>
              </section>
            )}
            {/* A run that cannot be read is not loading: no skeleton beside its gaps. */}
            {!problem && (
              <div className={HEADER_BLOCK}>
                <Skeleton lines={2} />
              </div>
            )}
          </div>
          <Well className="border border-border-hairline p-3">
            {problem ? (
              <GapNote>Progress is not known while this run cannot be read.</GapNote>
            ) : (
              <Skeleton lines={7} />
            )}
          </Well>
        </Tile>
        <Tile span={12} label="Activity, loading" className="cs-ops-card gap-2 p-3 sm:p-4">
          {problem ? <GapNote>No activity is known.</GapNote> : <Skeleton lines={3} />}
        </Tile>
      </Bento>
    </div>
  );
}

export function RunProgress({
  id,
  mode,
  initialResume,
  onNavigate,
}: {
  id: string;
  mode: Mode;
  initialResume?: boolean;
  onNavigate?: (path: string) => void;
}) {
  const { run, problem, why, report, notAssessable, tryAgain, checkAgain } = useRunPolling(id);
  const canPrepare = useCanPrepare();
  const { resumeOpen, openManual, closeModal, handleApproved } = useResumeModal(
    id,
    initialResume,
    canPrepare,
    run,
    onNavigate,
  );
  // The state leads the tab's title: a run left in a background tab says there whether it landed.
  const issuer = run?.issuer_name;
  const state = run ? WORDS[run.status] : undefined;
  useEffect(() => {
    document.title = `${state ? `${state} · ` : ""}${issuer || "Run progress"}${issuer ? " run" : ""} — Credit OS`;
  }, [issuer, state]);

  const view = deriveRunView(run, problem, report, canPrepare, notAssessable);
  const title = run?.issuer_name || "Run";
  return (
    <div className="cs-ops-page">
      <Breadcrumb href="/runs" root="Run activity">
        {title}
      </Breadcrumb>
      <PageHeader
        title={title}
        badges={<RunHeaderBadges run={run} mode={mode} />}
        actions={
          <RunHeaderActions
            id={id}
            report={report}
            showRestart={view.mayRestart && !view.restartable}
          />
        }
      />
      {view.runProblem && problem && (
        <RunProblemBanner
          problem={problem}
          runProblem={view.runProblem}
          why={why}
          onRetry={tryAgain}
        />
      )}
      {run ? (
        <section aria-label="Run activity" className="mt-3 grid gap-3">
          <RunStatusNotices
            id={id}
            run={run}
            live={view.live}
            stopped={view.stopped}
            report={report}
            reportProblem={view.reportProblem}
            canPrepare={canPrepare}
            onOpenResume={openManual}
            onCheckReport={checkAgain}
          />
          <Bento>
            <RunPipelineTile
              run={run}
              live={view.live}
              finished={view.finished}
              stages={view.stages}
              keyed={view.keyed}
              checked={view.checked}
              assessmentParts={view.assessmentParts}
              assessmentGaps={view.assessmentGaps}
            />
            <RunActivityTile events={run.events} lines={view.lines} />
          </Bento>
        </section>
      ) : problem === "missing" ? null : (
        <RunProgressFallback problem={problem} />
      )}
      {run && (
        <ResumeApprovalModal
          open={resumeOpen}
          runId={id}
          pathway={run.pathway}
          onClose={closeModal}
          onApproved={handleApproved}
        />
      )}
    </div>
  );
}
