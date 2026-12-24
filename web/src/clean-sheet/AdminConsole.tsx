import { Suspense, useCallback, useEffect, useState } from "react";
import { Tab, TabList, TabPanel, Tabs } from "@/components/application/tabs/tabs";
import { Skeleton } from "@/components/gap/Skeleton";
import {
  drawnModules,
  getContext,
  PATHWAYS,
  type Mode,
  type RunAccess,
} from "../pages/connected/api";
import { readAccount } from "../pages/connected/account";
import type { AdminTab } from "../pages/connected/connectedRoutes";
import { retryableLazy, TabLoadBoundary } from "../pages/connected/retryableLazy";
import { useResource } from "../pages/connected/useResource";
import { TextLink } from "../pages/run/TextLink";
import { CleanErrorState, InlineLimitation } from "./Limitations";
import { UnmatchedInputs } from "./UnmatchedInputs";

type RuntimeContext =
  | { status: "loading" | "retrying" | "unavailable" }
  | { status: "ready"; models: Record<string, string[]>; runAccess?: RunAccess };

type Shortcut = {
  title: string;
  description: string;
  href: string;
  visible: boolean;
};

type AdminConsoleProps = {
  mode: Mode;
  readOnly: boolean;
  signIn: boolean;
  signal: boolean;
  tab?: AdminTab;
  onTabChange?: (tab: AdminTab) => void;
};

const ADMIN_TABS = [
  ["overview", "Overview", retryableLazy(() => import("../pages/admin/tabs/OverviewHealthTab"))],
  ["spend", "Controls", retryableLazy(() => import("../pages/admin/tabs/SpendControlsTab"))],
  ["analytics", "Analytics", retryableLazy(() => import("../pages/admin/tabs/AnalyticsTab"))],
  ["users", "Users", retryableLazy(() => import("../pages/admin/tabs/UsersGovernanceTab"))],
  ["data", "Data", retryableLazy(() => import("../pages/admin/tabs/DataSourcesTab"))],
  ["maintenance", "Maintenance", retryableLazy(() => import("../pages/admin/tabs/MaintenanceTab"))],
] as const;

function runtimeModeLabel(mode: Mode, readOnly: boolean): string {
  if (readOnly) return "Read-only preview";
  return mode === "live" ? "Live service" : "Synthetic (no-cost test)";
}

const OFF_SENTENCE =
  "Sign-in is off in this local session. Accounts and invites are managed when sign-in is on.";

function Sentence({ text }: { text: string }) {
  return <p className="text-body text-[var(--cs-ink-secondary)]">{text}</p>;
}

function SignedInAccountTools({ signal }: { signal: boolean }) {
  const { value, error, retry } = useResource(readAccount);
  if (error || value === null)
    return <CleanErrorState title="Your account could not be loaded." onRetry={retry} />;
  if (value === undefined) return <p role="status">Loading account…</p>;
  return (
    <>
      <Sentence
        text={
          value.local
            ? "This device's profile is set by whoever starts the service."
            : "Use the Account menu to see your profile or sign out."
        }
      />
      {value.profile_type === "admin" && (
        <ul className="mt-2 flex flex-wrap gap-x-4">
          {signal && !value.local && (
            <li>
              <TextLink href="/signal#/signal/main/settings/accounts" className="min-h-8">
                Manage accounts
              </TextLink>
            </li>
          )}
          <li>
            <TextLink href="/settings#market-file" className="min-h-8 text-text-link">
              Market file settings
            </TextLink>
          </li>
        </ul>
      )}
    </>
  );
}

function preparationStatus(context: RuntimeContext, signIn: boolean, readOnly: boolean): string {
  if (readOnly) return "Read-only";
  if (!signIn) return "Open (local mode)";
  if (context.status === "loading" || context.status === "retrying") return "Checking…";
  if (context.status !== "ready" || !context.runAccess) return "Status unavailable";
  if (!context.runAccess.can_prepare) return "Cannot prepare runs";
  const name = context.runAccess.analyst_name;
  return name ? `Allowed (${name})` : "Analyst name required";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isModelMap(value: unknown): value is Record<string, string[]> {
  return (
    isRecord(value) &&
    Object.values(value).every(
      (efforts) => Array.isArray(efforts) && efforts.every((effort) => typeof effort === "string"),
    )
  );
}

/**
 * Clean-sheet Operations & Governance console at `/admin` reading real `/connected/context`
 * runtime metadata, configured pathways, model configuration, and session permissions.
 */
export function AdminConsole({
  mode,
  readOnly,
  signIn,
  signal,
  tab,
  onTabChange,
}: AdminConsoleProps) {
  const [context, setContext] = useState<RuntimeContext>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  const reload = useCallback(() => {
    setContext({ status: "retrying" });
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getContext(controller.signal, signIn)
      .then((result) => {
        if (controller.signal.aborted) return;
        const models: unknown = result.copilotModels === undefined ? {} : result.copilotModels;
        if (!isModelMap(models)) throw new Error("Configured models could not be read.");
        setContext({ status: "ready", models, runAccess: result.runAccess });
      })
      .catch((failure: unknown) => {
        if (controller.signal.aborted) return;
        console.warn("AdminConsole failed to read /connected/context", failure);
        setContext({ status: "unavailable" });
      });
    return () => {
      controller.abort();
    };
  }, [signIn, attempt]);

  const loading = context.status === "loading" || context.status === "retrying";
  const modelEntries = context.status === "ready" ? Object.entries(context.models) : [];
  const shortcuts: readonly Shortcut[] = [
    {
      title: "Run activity",
      description: "Monitor in-flight runs, queued slots, and resumable stopped runs.",
      href: "/runs",
      visible: !readOnly,
    },
    {
      title: "Start a run",
      description: "Inspect or submit governed analysis runs on configured pathways.",
      href: "/start",
      visible: !readOnly,
    },
    {
      title: "Workspace home",
      description: "Open the desk status and workspace destinations.",
      href: "/workspace",
      visible: signIn && mode === "live" && !readOnly,
    },
    {
      title: "Signal desk",
      description: "Open the credit news and watchlist desk.",
      href: "/signal",
      visible: signal && !readOnly,
    },
  ];
  const visibleShortcuts = shortcuts.filter((item) => item.visible);

  const overview = (
    <div className="cs-ops-page">
      {readOnly && (
        <InlineLimitation tone="warning" label="Read-only preview">
          This preview serves static reports without a writable run-start engine. Run submission is
          disabled.
        </InlineLimitation>
      )}

      {(context.status === "unavailable" || context.status === "retrying") && (
        <CleanErrorState
          title="Runtime context could not be loaded"
          description="Check that the Credit OS service is reachable, then try again."
          onRetry={reload}
          isRetrying={loading}
        />
      )}

      <section aria-labelledby="run-access-title" className="cs-ops-card">
        <h2 id="run-access-title" className="mb-1 text-h4 font-semibold text-text-primary">
          Run preparation access
        </h2>
        <p className="text-body font-semibold text-text-primary" role="status">
          {preparationStatus(context, signIn, readOnly)}
        </p>
        <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-3 border-t border-border-hairline pt-3">
          <div>
            <dt className="text-caption text-text-small-strong">Service mode</dt>
            <dd className="text-small text-text-primary">{runtimeModeLabel(mode, readOnly)}</dd>
          </div>
          <div>
            <dt className="text-caption text-text-small-strong">Sign-in</dt>
            <dd className="text-small text-text-primary">{signIn ? "Required" : "Off"}</dd>
          </div>
          <div>
            <dt className="text-caption text-text-small-strong">Signal desk</dt>
            <dd className="text-small text-text-primary">
              {signal && !readOnly ? "Available" : "Unavailable"}
            </dd>
          </div>
        </dl>
      </section>

      {signIn && <UnmatchedInputs />}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section aria-labelledby="pathways-title" className="cs-ops-card lg:col-span-7">
          <h2 id="pathways-title" className="mb-3 text-h4 font-semibold text-text-primary">
            Configured pathways
          </h2>
          {loading ? (
            <Skeleton lines={5} />
          ) : (
            <div className="overflow-x-auto">
              <table
                aria-labelledby="pathways-title"
                className="w-full border-collapse text-left text-small"
              >
                <thead>
                  <tr className="border-b border-[var(--cs-border)] text-caption text-text-small-strong">
                    <th className="py-2 pr-3 font-medium">Pathway</th>
                    <th className="px-3 py-2 text-right font-medium">Base modules</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--cs-border)]">
                  {Object.entries(PATHWAYS).map(([id, pathway]) => {
                    const moduleCount = drawnModules(pathway.modules).length;
                    return (
                      <tr key={id}>
                        <td className="py-2.5 pr-3 font-medium text-text-primary">
                          {pathway.label}
                        </td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-text-primary">
                          {id === "custom" ? "Analyst selection" : String(moduleCount)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <div className="flex flex-col gap-4 lg:col-span-5">
          <section aria-labelledby="models-title" className="cs-ops-card">
            <h2 id="models-title" className="mb-2 text-h4 font-semibold text-text-primary">
              Configured models
            </h2>
            {loading ? (
              <Skeleton lines={3} />
            ) : context.status === "unavailable" ? (
              <p className="text-small text-text-small-strong">Status unavailable</p>
            ) : modelEntries.length > 0 ? (
              <ul className="flex flex-col divide-y divide-[var(--cs-border)]">
                {modelEntries.map(([provider, efforts]) => (
                  <li key={provider} className="cs-ops-row">
                    <span className="font-medium text-[var(--cs-ink)]">{provider}</span>
                    <span className="min-w-0 font-mono text-caption wrap-anywhere text-text-small-strong">
                      {efforts.length > 0 ? efforts.join(", ") : "Standard"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-small text-text-small-strong">
                Default service model routing is active; no custom model overrides are configured.
              </p>
            )}
          </section>

          <section aria-labelledby="account-tools-title" className="cs-ops-card-soft">
            <h2 id="account-tools-title" className="mb-2 text-h4 font-semibold text-text-primary">
              Accounts and sign-in
            </h2>
            {signIn && mode === "live" && !readOnly ? (
              <SignedInAccountTools signal={signal} />
            ) : (
              <Sentence text={OFF_SENTENCE} />
            )}
          </section>

          {visibleShortcuts.length > 0 && (
            <section aria-labelledby="ops-shortcuts-title" className="cs-ops-card">
              <h2 id="ops-shortcuts-title" className="mb-2 text-h4 font-semibold text-text-primary">
                Operations shortcuts
              </h2>
              <ul className="divide-y divide-border-hairline">
                {visibleShortcuts.map(({ href, title, description }) => (
                  <li key={href} className="py-2 first:pt-0 last:pb-0">
                    <TextLink href={href} className="min-h-8">
                      {title}
                    </TextLink>
                    <p className="text-small text-text-small-strong">{description}</p>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="cs-ops-page">
      <header className="cs-ops-header">
        <div className="flex flex-col gap-1.5">
          <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Admin console</h1>
          <p className="reading-copy text-small text-text-small-strong">
            Review run access, configured pathways, and model routing.
          </p>
        </div>
      </header>
      <Tabs
        {...(tab === undefined ? { defaultSelectedKey: "overview" } : { selectedKey: tab })}
        onSelectionChange={(key) => {
          const nextTab = ADMIN_TABS.find(([id]) => id === key)?.[0];
          if (nextTab && nextTab !== tab) onTabChange?.(nextTab);
        }}
        className="min-w-0 gap-4"
      >
        <TabList aria-label="Admin sections" className="overflow-x-auto px-1">
          {ADMIN_TABS.map(([id, label]) => (
            <Tab key={id} id={id} className="min-h-8 px-3">
              {label}
            </Tab>
          ))}
        </TabList>
        {ADMIN_TABS.map(([id, label, chunk]) => (
          <TabPanel
            key={id}
            id={id}
            shouldForceMount={id === "overview"}
            className={({ isInert }) => (isInert ? "hidden" : "")}
          >
            <TabLoadBoundary
              onRetry={() => {
                chunk.reset();
              }}
            >
              <Suspense
                fallback={
                  <div role="status" aria-label={`Loading ${label.toLowerCase()}`}>
                    <Skeleton lines={3} />
                  </div>
                }
              >
                <chunk.Loaded>{id === "overview" ? overview : undefined}</chunk.Loaded>
              </Suspense>
            </TabLoadBoundary>
          </TabPanel>
        ))}
      </Tabs>
    </div>
  );
}
