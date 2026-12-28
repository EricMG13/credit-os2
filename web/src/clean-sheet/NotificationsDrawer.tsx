import {
  Component,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Bell01 } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { getActivity, type Activity, type EndedRun } from "../pages/connected/api";
import { retryableLazy } from "../pages/connected/retryableLazy";
import { readCompletedReports, type CompletedReport } from "../pages/connected/runActivityParts";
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

const NotificationsPanelChunk = retryableLazy(() => import("./NotificationsPanel"));
const NotificationsPanel = NotificationsPanelChunk.Loaded;

type PanelBoundaryProps = { children: ReactNode; onLoadError: () => void };

class NotificationsPanelBoundary extends Component<PanelBoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error): void {
    console.warn("NotificationsPanel failed to load", error);
    NotificationsPanelChunk.reset();
    this.props.onLoadError();
  }

  render() {
    return this.state.failed ? null : this.props.children;
  }
}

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

/**
 * Clean-sheet top-bar notifications trigger and lazy-loaded SlideoutMenu panel aggregating live run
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
  const [open, setOpen] = useState(false);
  const [hasOpened, setHasOpened] = useState(false);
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
  const liveItems = liveRuns.map((run) => ({ run, unread: isAfterMarker(run.started_at, readAt) }));
  const endedItems = endedRuns.map((run) => ({ run, unread: isAfterMarker(run.ended_at, readAt) }));
  const runUnread = activity
    ? liveItems.filter((item) => item.unread).length +
      endedItems.filter((item) => item.unread).length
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
          setHasOpened(true);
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

      {hasOpened && (
        <NotificationsPanelBoundary
          onLoadError={() => {
            setOpen(false);
            setHasOpened(false);
          }}
        >
          <Suspense fallback={null}>
            <NotificationsPanel
              open={open}
              onOpenChange={setOpen}
              signal={signal}
              updated={activity?.updated}
              hasActivity={activity !== null}
              loading={loading}
              error={error}
              screensError={screensError}
              screensRead={screensRead}
              screenItems={screenItems}
              liveItems={liveItems}
              endedItems={endedItems}
              unreadCount={unreadCount}
              onMarkAllRead={markAllRead}
              onClearResolved={clearResolved}
              onRefresh={refresh}
              onFollow={follow}
            />
          </Suspense>
        </NotificationsPanelBoundary>
      )}
    </>
  );
}
