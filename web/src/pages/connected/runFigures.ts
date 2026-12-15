import type { ActivityLine, ModuleStep, ModuleWord, RunFigure } from "../run/slice-activity";
import { moduleName, serviceText, type ConnectedRun as Run, type RunEvent } from "./api";

function amount(text: string | null | undefined): { value: number; text: string } | undefined {
  if (!text || !/^\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(text)) return;
  const value = Number(text);
  if (Number.isFinite(value)) return { value, text };
}

/** Round the service's decimal text half up; binary floats are used only for bar geometry. */
function usd({ text }: { text: string }) {
  const [mantissa = "", exponent = "0"] = text.toLowerCase().split("e");
  const [whole = "", fraction = ""] = mantissa.split(".");
  const digits = whole + fraction;
  if (BigInt(digits) === 0n) return "USD 0.00";
  const shift = Number(exponent) - fraction.length + 2;
  let cents: bigint;
  if (shift >= 0) cents = BigInt(digits) * 10n ** BigInt(shift);
  else if (-shift > digits.length) cents = 0n;
  else {
    const divisor = 10n ** BigInt(-shift);
    cents = (BigInt(digits) + divisor / 2n) / divisor;
  }
  return `USD ${String(cents / 100n)}.${String(cents % 100n).padStart(2, "0")}`;
}

export function spendFigure(run: Run): RunFigure {
  const spent = amount(run.spent);
  if (spent === undefined)
    return {
      value: null,
      bar: null,
      note: "Cap usage is unavailable; the budget journal could not be read",
    };
  const settled = amount(run.settled_spent);
  const held = amount(run.held);
  const breakdown =
    settled !== undefined && held !== undefined
      ? `; ${usd(settled)} settled, ${usd(held)} reserved or unknown`
      : "";
  const cap = amount(run.cap);
  if (!cap?.value)
    return {
      value: usd(spent),
      bar: null,
      note: `${cap?.value === 0 ? "Configured cap is USD 0.00" : "Cap is unavailable"}${breakdown}`,
    };
  return {
    value: usd(spent),
    bar: {
      value: Math.min(spent.value, cap.value),
      max: cap.value,
      label: `${usd(spent)} of ${usd(cap)} cap usage${breakdown}`,
    },
  };
}

/**
 * The cap and the two parts of cap usage as separate figures, each the service's amount through the
 * same rounding as `spendFigure`; null where the service gave none (the two parts only together).
 */
export function spendParts(run: Pick<Run, "cap" | "settled_spent" | "held">) {
  const cap = amount(run.cap);
  const settled = amount(run.settled_spent);
  const held = amount(run.held);
  const both = settled !== undefined && held !== undefined;
  return {
    cap: cap?.value ? usd(cap) : null,
    settled: both ? usd(settled) : null,
    held: both ? usd(held) : null,
  };
}

export function finishedFigure(run: Pick<Run, "modules">): RunFigure {
  const modules = run.modules.filter(([code]) => code !== "Report");
  const max = modules.length;
  if (max === 0) return { value: null, bar: null, note: "No analytical modules listed" };
  const value = modules.filter(([, state]) => state === "done").length;
  const text = `${String(value)} of ${String(max)}`;
  return { value: text, bar: { value, max, label: `${text} modules` } };
}

const STAMP = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

const CASE_DATE = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "long",
  year: "numeric",
});

const SHORT_CASE_DATE = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
});

function formatCaseDate(at: string, formatter: Intl.DateTimeFormat) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(at)) return at;
  const date = new Date(`${at}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === at
    ? formatter.format(date)
    : at;
}

/** The case date, distinct from the UTC time at which a run event happened. */
export function asOfDate(at: string) {
  return formatCaseDate(at, CASE_DATE);
}

/** Compact month-abbreviated case date for dense bento headers and action pills. */
export function shortAsOfDate(at: string) {
  return formatCaseDate(at, SHORT_CASE_DATE);
}

/** "16 Nov 2026, 14:32 UTC" for the service's UTC time; any other text is returned as it is. */
export function stamp(at: string) {
  const time = Date.parse(at);
  return Number.isFinite(time) ? `${STAMP.format(time)} UTC` : at;
}

function clock(timestamp: string) {
  return `${timestamp.slice(11, 19)} UTC`;
}

export function elapsedFigure(run: Run) {
  if (!run.started_at) return { value: null, note: "No start time recorded" };
  const end = run.ended_at || (run.status === "running" ? run.observed_at : "");
  const seconds = Math.floor((Date.parse(end) - Date.parse(run.started_at)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0)
    return { value: null, note: "Elapsed time is unavailable" };
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const value = [
    hours ? `${String(hours)} h` : "",
    minutes || hours ? `${String(minutes)} min` : "",
    `${String(seconds % 60)} s`,
  ]
    .filter(Boolean)
    .join(" ");
  const note = run.ended_at
    ? `${run.status === "finished" ? "Finished" : "Ended"} at ${clock(run.ended_at)}`
    : `Started at ${clock(run.started_at)}`;
  return { value, note };
}

const MILESTONES = {
  module_started: ["Running", "Module started."],
  module_accepted: ["Finished", "Module output accepted."],
  draft_rejected: ["Rejected", "Module draft rejected."],
  delivery_started: ["Running", "Report delivery started."],
  delivered: ["Finished", "Report delivered."],
  stopped: ["Interrupted", "Run execution stopped."],
  changes_not_produced: ["Not assessable", "Changes were unavailable for this run."],
  model_not_published: ["Not assessable", "The financial model was unavailable for publication."],
} as const satisfies Record<RunEvent["kind"], [ActivityLine["state"], string]>;

const warnedKinds = new Set<string>();

/** The milestone for an event kind, or undefined (warned once per kind) for one this build does not
 * list, such as a newer service's: the feed skips it rather than failing the page. */
function milestoneFor(kind: string): readonly [ActivityLine["state"], string] | undefined {
  if (Object.hasOwn(MILESTONES, kind)) return MILESTONES[kind as RunEvent["kind"]];
  if (!warnedKinds.has(kind)) {
    warnedKinds.add(kind);
    console.warn(`Run progress skips an unlisted event kind: ${kind}`);
  }
}

export function feedLines(run: Run): ActivityLine[] {
  const lines: ActivityLine[] = [];
  if (run.claimed_at)
    lines.push({
      who: run.submitted_by || "Run",
      time: clock(run.claimed_at),
      state: "Queued",
      text: "Run registered.",
    });
  if (run.started_at)
    lines.push({ who: "Run", time: clock(run.started_at), state: "Running", text: "Run started." });
  for (const event of run.events ?? []) {
    const milestone = milestoneFor(event.kind);
    if (!milestone) continue;
    const [state, text] = milestone;
    lines.push({
      who: event.module ? moduleName(event.module, run.pathway) : "Run",
      time: clock(event.at),
      state,
      text,
    });
  }
  if (run.ended_at && run.status !== "running" && run.status !== "queued") {
    const word = {
      finished: "Finished",
      failed: "Failed",
      capped: "Capped",
      rejected: "Rejected",
      interrupted: "Interrupted",
    } as const;
    lines.push({
      who: "Run",
      time: clock(run.ended_at),
      state: word[run.status],
      text: [`Run ${run.status}.`, serviceText(run.reason, run.pathway)].filter(Boolean).join(" "),
    });
  }
  return lines.reverse();
}

/** The word for a module's state. A module the run stopped at reads "Interrupted", unless the
 * checks stopped the run there (`refused`): then it is the module the run could not assess. */
export function moduleWord(
  state: Run["modules"][number][1],
  live: boolean,
  refused = false,
): ModuleWord {
  if (state === "done") return "Finished";
  if (state === "running" && live) return "Running";
  if (state === "stopped" || state === "running") return refused ? "Not assessable" : "Interrupted";
  return live ? "Queued" : "Not run";
}

function lastOpenStart(events: readonly RunEvent[], code: string) {
  let start = -1;
  let accepted = -1;
  events.forEach((event, index) => {
    if (event.module !== code) return;
    if (event.kind === "module_started") start = index;
    if (event.kind === "module_accepted") accepted = index;
  });
  return start > accepted ? start : -1;
}

/** The module the checks stopped the run at, in a failed run whose recorded stop was the checks':
 * the earliest in plan order (`run.modules`: modules can run at once and the others in flight are
 * bystanders) of the open modules (started and not accepted since) whose drafts were rejected since
 * that start (so an earlier recovered rejection before acceptance is ignored); where it names none,
 * the earliest open module in plan order, then the last started module. A module that ended
 * without ever submitting a draft leaves no `draft_rejected` event, so it cannot be named by its
 * drafts; the fallbacks apply. A run that ended any other way (a model provider's call, the ruling,
 * an interruption, a launcher that exited, a failure the scheduler found after a clean exit) has
 * none. */
function refusedModule(run: Run) {
  if (run.status !== "failed" || run.stopped_by !== "checker") return;
  const events = run.events ?? [];
  const openStart = new Map<string, number>();
  for (const [code, state] of run.modules) {
    if (code === "Report" || state === "done" || state === "waiting") continue;
    const start = lastOpenStart(events, code);
    if (start >= 0) openStart.set(code, start);
  }
  // The first module in plan order with a rejected draft in its current open attempt is where the
  // run stopped: the failure reported is the earliest in plan order, and a later rejection
  // elsewhere is a bystander's.
  const rejectedCodes = new Set(
    events
      .filter((event, index) => {
        if (event.kind !== "draft_rejected" || !event.module) return false;
        const start = openStart.get(event.module);
        return start !== undefined && index > start;
      })
      .map((event) => event.module),
  );
  const rejected = run.modules.map(([code]) => code).find((code) => rejectedCodes.has(code));
  const lastStarted = events.filter((event) => event.kind === "module_started").at(-1)?.module;
  const lastDone = run.modules.some(([code, state]) => code === lastStarted && state === "done");
  return (
    rejected ??
    run.modules.map(([code]) => code).find((code) => openStart.has(code)) ??
    (lastDone ? undefined : lastStarted)
  );
}

function stoppedDetail(run: Run, code: string) {
  const events = run.events ?? [];
  const start = lastOpenStart(events, code);
  const rejected =
    start < 0
      ? 0
      : events.filter(
          (event, index) =>
            event.kind === "draft_rejected" && event.module === code && index > start,
        ).length;
  if (rejected === 0) return "The run stopped here.";
  const times = rejected === 1 ? "once" : `${String(rejected)} times`;
  return `The run stopped here after the checks rejected its draft ${times}.`;
}

/** The run page's module rows. Only what the run's record shows is said: the module the checks
 * stopped the run at, and how many drafts of it they rejected. */
export function moduleSteps(
  run: Run,
  live: boolean,
  notAssessable: readonly string[] = [],
): ModuleStep[] {
  const refused = refusedModule(run);
  return run.modules.map(([code, state]): ModuleStep => {
    const published = state === "done" && notAssessable.includes(code);
    const word = published ? "Not assessable" : moduleWord(state, live, code === refused);
    return {
      kind: "module",
      name: moduleName(code, run.pathway),
      state: word,
      detail: word === "Not assessable" && !published ? stoppedDetail(run, code) : null,
    };
  });
}
