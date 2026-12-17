import { type ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";
import { Bell01, CheckDone01, PlayCircle, Signal01 } from "@untitledui/icons";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import {
  getActivity,
  pathwayName,
  serviceText,
  type Activity,
  type EndedRun,
} from "../pages/connected/api";
import { readCompletedReports, type CompletedReport } from "../pages/connected/runActivityParts";
import { stamp } from "../pages/connected/runFigures";
import { CleanEmptyState, CleanErrorState } from "./Limitations";
import {
  getScreenNotifications,
  markScreenNotificationReadOnLeave,
  markScreenNotificationsRead,
  type ScreenNotification,
} from "./screenNotifications";

const READ_AT_STORAGE_KEY = "credit-os:notifications-read-at";
const CLEARED_RUNS_STORAGE_KEY = "credit-os:notifications-cleared-runs";
const DATED_RUN_ID = /^(\d{8}-\d{6})-(\d+)\b/;

function compareDatedRunIds(a: string, b: string): number {
  const ma = DATED_RUN_ID.exec(a);
  const mb = DATED_RUN_ID.exec(b);
  if (!ma || !mb) return 0;
  const [, dateA = "", seqAStr = "0"] = ma;
  const [, dateB = "", seqBStr = "0"] = mb;
  if (dateA !== dateB) return dateA > dateB ? 1 : -1;
  const seqA = Number(seqAStr);
  const seqB = Number(seqBStr);
  return seqA === seqB ? 0 : seqA > seqB ? 1 : -1;
}

const clearedRunKey = (run: EndedRun): string => `${run.id}@${run.ended_at}`;

function readClearedRuns(): Set<string> {
  try {
    if (typeof window === "undefined") return new Set();
    const raw = window.localStorage.getItem(CLEARED_RUNS_STORAGE_KEY);
    if (!raw) return new Set();
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed)
      ? new Set(parsed.filter((item): item is string => typeof item === "string"))
      : new Set();
  } catch (error: unknown) {
    // Fail-open when browser storage is blocked or corrupted in restricted contexts.
    console.warn("Unable to read cleared notification runs from localStorage", error);
    return new Set();
  }
}

function writeClearedRuns(ids: ReadonlySet<string>): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(CLEARED_RUNS_STORAGE_KEY, JSON.stringify([...ids]));
  } catch (error: unknown) {
    // Fail-open when browser storage is blocked or full; in-memory state still updates.
    console.warn("Unable to save cleared notification runs to localStorage", error);
  }
}

function maxTimestamp(...values: (string | undefined)[]): string {
  let best: string | undefined;
  let bestMs = Number.NEGATIVE_INFINITY;
  for (const value of values) {
    if (!value) continue;
    const ms = Date.parse(value);
    if (!Number.isNaN(ms) && ms > bestMs) {
      bestMs = ms;
      best = value;
    }
  }
  return best ?? new Date().toISOString();
}

function isSupersededByReport(
  run: EndedRun & { active_resume?: string },
  reports: readonly CompletedReport[] | null,
): boolean {
  if (run.active_resume) return true;
  if (!reports || !DATED_RUN_ID.test(run.id)) return false;
  return reports.some(
    (report) =>
      compareDatedRunIds(report.id, run.id) > 0 &&
      report.pathway === run.pathway &&
      report.issuer.trim().toLowerCase() === run.issuer_name.trim().toLowerCase(),
  );
}

/** How often the closed bell reads the unread count again (R17-32), besides on mount and focus. */
const UNREAD_POLL_MS = 60_000;
const READ_FAILED = "Could not load screen notifications.";
const MARK_FAILED = "Could not mark screen notifications read.";

const ENDED_LABELS: Record<EndedRun["status"], "Failed" | "Capped" | "Rejected" | "Interrupted"> = {
  failed: "Failed",
  capped: "Capped",
  rejected: "Rejected",
  interrupted: "Interrupted",
};

function readStoredReadAt(): string | null {
  try {
    if (typeof window === "undefined") return null;
    const raw = window.localStorage.getItem(READ_AT_STORAGE_KEY);
    return raw && !Number.isNaN(Date.parse(raw)) ? raw : null;
  } catch (error: unknown) {
    // Fail-open when browser storage is blocked or unavailable in restricted contexts.
    console.warn("Unable to read notifications read marker from localStorage", error);
    return null;
  }
}

function writeStoredReadAt(iso: string): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(READ_AT_STORAGE_KEY, iso);
  } catch (error: unknown) {
    // Fail-open when browser storage is blocked or full; in-memory state still updates.
    console.warn("Unable to save notifications read marker to localStorage", error);
  }
}

function isAfterMarker(iso: string | undefined, readAt: string | null): boolean {
  if (!iso) return false;
  if (!readAt) return true;
  return Date.parse(iso) > Date.parse(readAt);
}

type NotificationRunItem = {
  id: string;
  issuerName: string;
  pathway: string;
  state: "Running" | "Queued" | "Failed" | "Capped" | "Rejected" | "Interrupted";
  live?: boolean;
  timestampLabel: string;
  unread: boolean;
  reason?: string;
};

type RowProps = {
  href: string;
  title: string;
  onClick?: () => void;
  trailing: ReactNode;
  children?: ReactNode;
};

function NotificationRow({ href, title, onClick, trailing, children }: RowProps) {
  return (
    <li className="cs-ops-row flex-col items-stretch gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <a
          href={href}
          onClick={onClick}
          className="inline-flex min-h-8 min-w-8 items-center text-small font-semibold text-text-primary no-underline hover:text-text-link"
        >
          {title}
        </a>
        {trailing}
      </div>
      {children}
    </li>
  );
}

function NotificationRunSection({
  label,
  title,
  items,
}: {
  label: string;
  title: string;
  items: readonly NotificationRunItem[];
}) {
  if (items.length === 0) return null;
  return (
    <section aria-label={label} className="flex flex-col gap-2">
      <h3 className="text-caption font-medium text-text-small-strong">
        {title} ({String(items.length)})
      </h3>
      <ul className="cs-ops-card flex flex-col divide-y divide-[var(--cs-border)] p-4">
        {items.map((item) => (
          <NotificationRow
            key={item.id}
            href={`/run/${encodeURIComponent(item.id)}`}
            title={item.issuerName || "Issuer not named"}
            trailing={
              <div className="flex items-center gap-2">
                {item.unread && <span aria-label="Unread" className="cs-ops-bell-dot shrink-0" />}
                <StatusBadge set="Run states" state={item.state} live={item.live} />
              </div>
            }
          >
            <p className="text-caption text-text-small-strong">
              {pathwayName(item.pathway)}
              {item.timestampLabel ? ` · ${item.timestampLabel}` : ""}
            </p>
            {item.reason && (
              <p className="text-small text-text-small-strong">
                {serviceText(item.reason, item.pathway)}
              </p>
            )}
          </NotificationRow>
        ))}
      </ul>
    </section>
  );
}

/** The issuer's coverage page, where a screen notification's issuer is read in full. */
const coverageHref = (issuer: string) => `/coverage?issuer=${encodeURIComponent(issuer)}`;

/** A level crossing's message names the figure and the level but not the issuer; the others do. */
function screenTitle(item: ScreenNotification): string {
  return item.kind === "level" ? `${item.issuerName}: ${item.message}` : item.message;
}

function ScreenNotificationSection({
  items,
  onFollow,
}: {
  items: readonly ScreenNotification[];
  onFollow: (item: ScreenNotification) => void;
}) {
  if (items.length === 0) return null;
  return (
    <section aria-label="Screen notifications" className="flex flex-col gap-2">
      <h3 className="text-caption font-medium text-text-small-strong">
        Saved screens ({String(items.length)})
      </h3>
      <ul className="cs-ops-card flex flex-col divide-y divide-[var(--cs-border)] p-4">
        {items.map((item) => (
          <NotificationRow
            key={item.id}
            href={coverageHref(item.issuer)}
            title={screenTitle(item)}
            onClick={() => {
              onFollow(item);
            }}
            trailing={
              !item.read && <span aria-label="Unread" className="cs-ops-bell-dot shrink-0" />
            }
          >
            {item.at ? (
              <p className="text-caption text-text-small-strong">{stamp(item.at)}</p>
            ) : null}
          </NotificationRow>
        ))}
      </ul>
    </section>
  );
}

/**
 * Clean-sheet top-bar notifications trigger and SlideoutMenu drawer aggregating live run
 * activity, the account's screen notifications and an optional Signal feed jump. With `watch`
 * the closed bell shows the unread count: read on mount, on window focus and visibility, and
 * every 60 s (R17-32). Without it (synthetic mode, no sign-in) it fetches only when opened, so
 * those pages make no unsolicited request.
 */
export function NotificationsBell({
  readOnly,
  signal,
  watch = false,
}: {
  readOnly: boolean;
  signal: boolean;
  /** A signed-in account on a live service: the closed bell reads its unread count (R17-32). */
  watch?: boolean;
}) {
  const headingId = useId();
  const [open, setOpen] = useState(false);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  // null: none to show (signed out, or no saved screens here); read from the server, not storage.
  const [screens, setScreens] = useState<readonly ScreenNotification[] | null>(null);
  const [screensError, setScreensError] = useState<string | null>(null);
  // The drawer's own screen read: "All caught up" needs it done and not failed (E-SH-05).
  const [screensRead, setScreensRead] = useState<"pending" | "done" | "failed">("pending");
  const [readAt, setReadAt] = useState<string | null>(() => readStoredReadAt());
  const [clearedRunIds, setClearedRunIds] = useState<Set<string>>(() => readClearedRuns());
  const [reports, setReports] = useState<CompletedReport[] | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const quietRef = useRef<AbortController | null>(null);

  // `quiet` is the closed bell's read of the unread count: it keeps what it held and says nothing
  // on a failure but the console (the next read tries again); the drawer's own read says so.
  const read = useCallback(async (quiet: boolean) => {
    const ref = quiet ? quietRef : abortRef;
    ref.current?.abort();
    const controller = new AbortController();
    ref.current = controller;
    if (!quiet) {
      setLoading(true);
      setError(false);
      setScreensError(null);
      setScreensRead("pending");
    }
    void getScreenNotifications(controller.signal).then(
      (found) => {
        if (controller.signal.aborted) return;
        setScreens(found);
        // A drawer read is done on success; a quiet poll only clears an earlier failure.
        setScreensRead((was) => (quiet && was === "pending" ? was : "done"));
        // A good read ends a read failure only; a failed mark-read stays until one succeeds.
        setScreensError((was) => (was === READ_FAILED ? null : was));
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        console.warn("Notifications could not read /connected/notifications", failure);
        if (!quiet) {
          setScreensError(READ_FAILED);
          setScreensRead("failed");
        }
      },
    );
    try {
      const [next, nextReports] = await Promise.all([
        getActivity(controller.signal),
        readCompletedReports(controller.signal),
      ]);
      if (controller.signal.aborted) return;
      setActivity(next);
      if (nextReports !== null) setReports(nextReports);
    } catch (failure: unknown) {
      if (
        controller.signal.aborted ||
        (failure instanceof DOMException && failure.name === "AbortError")
      ) {
        return;
      }
      console.warn("Notifications could not read /connected/activity", failure);
      if (!quiet) setError(true);
    } finally {
      if (!quiet && !controller.signal.aborted) setLoading(false);
    }
  }, []);
  const refresh = useCallback(() => read(false), [read]);

  useEffect(() => {
    if (readOnly || !watch) return undefined;
    const again = () => {
      if (document.visibilityState !== "hidden") void read(true);
    };
    again();
    const timer = window.setInterval(again, UNREAD_POLL_MS);
    window.addEventListener("focus", again);
    document.addEventListener("visibilitychange", again);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", again);
      document.removeEventListener("visibilitychange", again);
    };
  }, [read, readOnly, watch]);

  useEffect(
    () => () => {
      abortRef.current?.abort();
      quietRef.current?.abort();
    },
    [],
  );

  if (readOnly) return null;

  const liveRuns = activity?.runs ?? [];
  const rawEndedRuns = (activity?.ended ?? []) as (EndedRun & { active_resume?: string })[];
  const endedRuns = rawEndedRuns.filter(
    (run) => !clearedRunIds.has(clearedRunKey(run)) && !isSupersededByReport(run, reports),
  );
  const screenItems = screens ?? [];
  const screenUnread = screenItems.filter((item) => !item.read).length;
  const runUnread = activity
    ? liveRuns.filter((run) => isAfterMarker(run.started_at, readAt)).length +
      endedRuns.filter((run) => isAfterMarker(run.ended_at, readAt)).length
    : 0;
  const unreadCount = runUnread + screenUnread;

  const markAllRead = () => {
    // Advance past every visible item timestamp so clock or snapshot skew never leaves stale unread counts.
    if (activity) {
      const now = maxTimestamp(
        activity.updated,
        ...liveRuns.map((run) => run.started_at),
        ...endedRuns.map((run) => run.ended_at),
      );
      setReadAt(now);
      writeStoredReadAt(now);
    }
    const loaded = screenItems.filter((item) => !item.read).map((item) => item.id);
    if (loaded.length === 0) return;
    // Only the notifications this list shows are marked, so one stored after it loaded stays
    // unread. The server marks them; the list shows them read only once it did.
    markScreenNotificationsRead(loaded).then(
      () => {
        setScreensError((was) => (was === MARK_FAILED ? null : was));
        const marked = new Set(loaded);
        setScreens((held) =>
          (held ?? []).map((item) => (marked.has(item.id) ? { ...item, read: true } : item)),
        );
      },
      (failure: unknown) => {
        console.warn("Notifications drawer could not mark screen notifications read", failure);
        setScreensError(MARK_FAILED);
      },
    );
  };

  const clearResolved = () => {
    if (endedRuns.length === 0) return;
    const next = new Set(clearedRunIds);
    for (const run of endedRuns) next.add(clearedRunKey(run));
    setClearedRunIds(next);
    writeClearedRuns(next);
  };

  // Following a link marks that notification read (R17-41): the request is sent with keepalive
  // and not waited for; the list shows it read now, and unread again if the server refused.
  const follow = (item: ScreenNotification) => {
    if (item.read) return;
    const show = (read: boolean) => {
      setScreens((held) =>
        (held ?? []).map((one) => (one.id === item.id ? { ...one, read } : one)),
      );
    };
    show(true);
    markScreenNotificationReadOnLeave(item.id).catch((failure: unknown) => {
      console.warn("Notifications drawer could not mark a followed notification read", failure);
      show(false);
    });
  };

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setOpen(true);
          void refresh();
        }}
        aria-label={
          unreadCount > 0 ? `Notifications, ${String(unreadCount)} unread` : "Notifications"
        }
        aria-haspopup="dialog"
        aria-expanded={open}
        className="cs-util-btn"
      >
        <Bell01 aria-hidden className="size-4 text-[var(--cs-ink-muted)]" />
        <span>Notifications</span>
        {unreadCount > 0 && (
          <span aria-hidden>
            <Badge size="sm" color="brand">
              {String(unreadCount)}
            </Badge>
          </span>
        )}
      </button>

      <SlideoutMenu
        isOpen={open}
        onOpenChange={setOpen}
        isDismissable
        aria-labelledby={headingId}
        className="z-50"
      >
        {({ close }) => (
          <>
            <SlideoutMenu.Header
              onClose={close}
              className="border-b border-[var(--cs-border)] pb-4"
            >
              <div className="flex flex-col gap-1 pr-8">
                <h2 id={headingId} className="text-h3 font-semibold text-[var(--cs-ink)]">
                  Notifications
                </h2>
                <p className="text-small text-[var(--cs-ink-secondary)]">
                  {activity?.updated
                    ? `Saved-screen alerts and run activity as of ${stamp(activity.updated)}`
                    : "Saved-screen alerts and run activity"}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  color="secondary"
                  iconLeading={CheckDone01}
                  isDisabled={unreadCount === 0}
                  onPress={markAllRead}
                >
                  Mark all read
                </Button>
                <Button
                  size="sm"
                  color="tertiary"
                  isDisabled={endedRuns.length === 0}
                  onPress={clearResolved}
                >
                  Clear resolved
                </Button>
                <Button
                  size="sm"
                  color="tertiary"
                  isDisabled={loading}
                  onPress={() => {
                    void refresh();
                  }}
                >
                  {loading ? "Refreshing…" : "Refresh"}
                </Button>
              </div>
            </SlideoutMenu.Header>

            <SlideoutMenu.Content className="py-4">
              {signal && (
                <a
                  href="/signal"
                  className="cs-ops-card-accent flex items-center justify-between gap-3 no-underline"
                >
                  <span className="flex items-center gap-2.5 text-small font-semibold text-[var(--cs-accent)]">
                    <Signal01 aria-hidden className="size-4 shrink-0" />
                    <span>Open Signal unread feed</span>
                  </span>
                  <span className="text-caption text-[var(--cs-ink-secondary)]">Market feed</span>
                </a>
              )}

              {error && (
                <CleanErrorState
                  title="Could not load run notifications"
                  description="Check that the Credit OS service is running, then try again."
                  onRetry={() => refresh()}
                  isRetrying={loading}
                />
              )}

              {!error && loading && !activity && (
                <p role="status" className="text-small text-[var(--cs-ink-secondary)]">
                  Loading run notifications…
                </p>
              )}

              {screensError !== null && (
                <p role="alert" className="text-small text-[var(--color-error-text)]">
                  {screensError}
                </p>
              )}

              <ScreenNotificationSection items={screenItems} onFollow={follow} />

              {!error &&
                screensError === null &&
                screensRead === "done" &&
                activity &&
                liveRuns.length === 0 &&
                endedRuns.length === 0 &&
                screenItems.length === 0 && (
                  <CleanEmptyState
                    icon={PlayCircle}
                    title="All caught up"
                    description="No saved-screen alerts, and no active or recently ended runs, are listed right now."
                    action={{ label: "Open Run activity", href: "/runs" }}
                  />
                )}

              <NotificationRunSection
                label="In-flight runs"
                title="In flight"
                items={liveRuns.map((run) => ({
                  id: run.id,
                  issuerName: run.issuer_name,
                  pathway: run.pathway,
                  state: run.status === "running" ? "Running" : "Queued",
                  live: run.status === "running",
                  timestampLabel: run.started_at ? `Started ${stamp(run.started_at)}` : "",
                  unread: isAfterMarker(run.started_at, readAt),
                }))}
              />

              <NotificationRunSection
                label="Stopped runs"
                title="Ended without a report"
                items={endedRuns.map((run) => ({
                  id: run.id,
                  issuerName: run.issuer_name,
                  pathway: run.pathway,
                  state: ENDED_LABELS[run.status],
                  timestampLabel: run.ended_at ? `Ended ${stamp(run.ended_at)}` : "",
                  unread: isAfterMarker(run.ended_at, readAt),
                  reason: run.reason,
                }))}
              />
            </SlideoutMenu.Content>

            <SlideoutMenu.Footer className="flex items-center justify-between gap-3">
              <a
                href="/runs"
                className="text-small font-semibold text-[var(--cs-accent)] no-underline hover:underline"
              >
                Open Run activity
              </a>
              <Button size="sm" color="secondary" onPress={close}>
                Close
              </Button>
            </SlideoutMenu.Footer>
          </>
        )}
      </SlideoutMenu>
    </>
  );
}
