import { type ReactNode, useId } from "react";
import { CheckDone01, PlayCircle } from "@untitledui/icons";
import { SlideoutMenu } from "@/components/application/slideout-menus/slideout-menu";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import { pathwayName, serviceText, type EndedRun, type LiveRun } from "../pages/connected/api";
import { stamp } from "../pages/connected/runFigures";
import { TextLink } from "../pages/run/TextLink";
import { CleanEmptyState, CleanErrorState } from "./Limitations";
import type { ScreenNotification } from "./screenNotifications";

const ENDED_LABELS: Record<EndedRun["status"], "Failed" | "Capped" | "Rejected" | "Interrupted"> = {
  failed: "Failed",
  capped: "Capped",
  rejected: "Rejected",
  interrupted: "Interrupted",
};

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
                {item.unread && (
                  <>
                    <span className="sr-only">Unread</span>
                    <span aria-hidden="true" className="cs-ops-bell-dot shrink-0" />
                  </>
                )}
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
              !item.read && (
                <>
                  <span className="sr-only">Unread</span>
                  <span aria-hidden="true" className="cs-ops-bell-dot shrink-0" />
                </>
              )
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

type NotificationsPanelProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  signal: boolean;
  updated: string | undefined;
  hasActivity: boolean;
  loading: boolean;
  error: boolean;
  screensError: string | null;
  screensRead: "pending" | "done" | "failed";
  screenItems: readonly ScreenNotification[];
  liveItems: readonly { run: LiveRun; unread: boolean }[];
  endedItems: readonly { run: EndedRun; unread: boolean }[];
  unreadCount: number;
  onMarkAllRead: () => void;
  onClearResolved: () => void;
  onRefresh: () => Promise<void>;
  onFollow: (item: ScreenNotification) => void;
};

/** Lazy-loaded SlideoutMenu panel displaying screen notifications and run activity. */
export default function NotificationsPanel({
  open,
  onOpenChange,
  signal,
  updated,
  hasActivity,
  loading,
  error,
  screensError,
  screensRead,
  screenItems,
  liveItems,
  endedItems,
  unreadCount,
  onMarkAllRead,
  onClearResolved,
  onRefresh,
  onFollow,
}: NotificationsPanelProps) {
  const headingId = useId();
  return (
    <SlideoutMenu
      isOpen={open}
      onOpenChange={onOpenChange}
      isDismissable
      aria-labelledby={headingId}
      className="z-50"
    >
      {({ close }) => (
        <>
          <SlideoutMenu.Header onClose={close} className="border-b border-[var(--cs-border)] pb-4">
            <div className="flex flex-col gap-1 pr-8">
              <h2 id={headingId} className="text-h3 font-semibold text-[var(--cs-ink)]">
                Notifications
              </h2>
              <p className="text-small text-[var(--cs-ink-secondary)]">
                {updated
                  ? `Saved-screen alerts and run activity as of ${stamp(updated)}`
                  : "Saved-screen alerts and run activity"}
              </p>
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                color="secondary"
                iconLeading={CheckDone01}
                isDisabled={unreadCount === 0}
                onPress={onMarkAllRead}
              >
                Mark all read
              </Button>
              <Button
                size="sm"
                color="tertiary"
                isDisabled={endedItems.length === 0}
                onPress={onClearResolved}
              >
                Clear resolved
              </Button>
              <Button
                size="sm"
                color="tertiary"
                isDisabled={loading}
                onPress={() => {
                  void onRefresh();
                }}
              >
                {loading ? "Refreshing…" : "Refresh"}
              </Button>
            </div>
          </SlideoutMenu.Header>

          <SlideoutMenu.Content className="py-4">
            {error && (
              <CleanErrorState
                title="Could not load run notifications"
                description="Check that the Credit OS service is running, then try again."
                onRetry={() => onRefresh()}
                isRetrying={loading}
              />
            )}

            {!error && loading && !hasActivity && (
              <p role="status" className="text-small text-[var(--cs-ink-secondary)]">
                Loading run notifications…
              </p>
            )}

            {screensError !== null && (
              <p role="alert" className="text-small text-[var(--color-error-text)]">
                {screensError}
              </p>
            )}

            <ScreenNotificationSection items={screenItems} onFollow={onFollow} />

            {!error &&
              !loading &&
              screensError === null &&
              screensRead === "done" &&
              hasActivity &&
              liveItems.length === 0 &&
              endedItems.length === 0 &&
              screenItems.length === 0 && (
                <CleanEmptyState
                  icon={PlayCircle}
                  title="All caught up"
                  description="No saved-screen alerts, and no active or recently ended runs, are listed right now."
                />
              )}

            <NotificationRunSection
              label="In-flight runs"
              title="In flight"
              items={liveItems.map(({ run, unread }) => ({
                id: run.id,
                issuerName: run.issuer_name,
                pathway: run.pathway,
                state: run.status === "running" ? "Running" : "Queued",
                live: run.status === "running",
                timestampLabel: run.started_at ? `Started ${stamp(run.started_at)}` : "",
                unread,
              }))}
            />

            <NotificationRunSection
              label="Stopped runs"
              title="Ended without a report"
              items={endedItems.map(({ run, unread }) => ({
                id: run.id,
                issuerName: run.issuer_name,
                pathway: run.pathway,
                state: ENDED_LABELS[run.status],
                timestampLabel: run.ended_at ? `Ended ${stamp(run.ended_at)}` : "",
                unread,
                reason: run.reason,
              }))}
            />
          </SlideoutMenu.Content>

          <SlideoutMenu.Footer className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              <TextLink href="/runs" className="min-h-8">
                Open Run activity
              </TextLink>
              {signal && (
                <TextLink href="/signal" className="min-h-8">
                  Open Signal
                </TextLink>
              )}
            </div>
            <Button size="sm" color="secondary" onPress={close}>
              Close
            </Button>
          </SlideoutMenu.Footer>
        </>
      )}
    </SlideoutMenu>
  );
}
