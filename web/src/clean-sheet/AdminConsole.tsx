import { useCallback, useEffect, useState } from "react";
import { ArrowRight, PlayCircle, ShieldTick, Sliders04 } from "@untitledui/icons";
import { Skeleton } from "@/components/gap/Skeleton";
import {
  drawnModules,
  getContext,
  PATHWAYS,
  type Mode,
  type RunAccess,
} from "../pages/connected/api";
import { CleanErrorState, InlineLimitation } from "./Limitations";
import { formatCapUsd } from "./opsData";
import { readAccount } from "../pages/connected/account";
import { useResource } from "../pages/connected/useResource";

type ContextSnapshot = {
  caps: Record<string, string>;
  copilotModels?: Record<string, string[]>;
  runAccess?: RunAccess;
};

type Shortcut = {
  title: string;
  description: string;
  href: string;
  visible: boolean;
};

function runtimeModeLabel(mode: Mode, readOnly: boolean): string {
  if (readOnly) return "Read-only preview";
  return mode === "live" ? "Live service" : "Synthetic (no-cost test)";
}

function MarketFileShortcut() {
  const { value } = useResource(readAccount);
  if (value?.profile_type !== "admin") return null;
  return (
    <a
      href="/settings#market-file"
      className="inline-flex min-h-8 items-center self-start rounded-ds-sm text-small font-semibold text-text-link hover:underline focus-visible:outline-2 focus-visible:outline-focus"
    >
      {/* PROPOSED copy (plan §3.6): the owner may reword it. */}
      RV book settings
    </a>
  );
}

/**
 * The Account-menu line. Where the service runs locally (the account read says `local`) there is
 * no passcode and no sign-in, so it names who sets the profile; until that read says so, and when
 * it fails, the Entra sentence stands.
 */
function AccountSentence({ signIn }: { signIn: boolean }) {
  return signIn ? <SignedInSentence /> : <Sentence text={OFF_SENTENCE} />;
}

const OFF_SENTENCE =
  "Sign-in enforcement is off in this local session; account passcodes are managed when Entra sign-in is enabled.";

function Sentence({ text }: { text: string }) {
  return <p className="text-small text-[var(--cs-ink-secondary)]">{text}</p>;
}

function SignedInSentence() {
  const { value } = useResource(readAccount);
  return (
    <Sentence
      text={
        value?.local === true
          ? "This device's profile is set by whoever starts the service."
          : "Use the Account menu in the left rail to view your active Reader, Analyst, or Admin role, apply an Admin passcode, or sign out."
      }
    />
  );
}

/**
 * Clean-sheet Operations & Governance console at `/admin` reading real `/connected/context`
 * runtime metadata, pathway USD caps, model configuration, and session permissions.
 */
export function AdminConsole({
  mode,
  readOnly,
  signIn,
  signal,
}: {
  mode: Mode;
  readOnly: boolean;
  signIn: boolean;
  signal: boolean;
}) {
  const [data, setData] = useState<ContextSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const reload = useCallback(() => {
    setLoading(true);
    setError(false);
    setAttempt((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getContext(controller.signal, signIn)
      .then((result) => {
        if (controller.signal.aborted) return;
        setData({
          caps: result.caps,
          copilotModels: result.copilotModels,
          runAccess: result.runAccess,
        });
        setLoading(false);
      })
      .catch((failure: unknown) => {
        if (controller.signal.aborted) return;
        console.warn("AdminConsole failed to read /connected/context", failure);
        setError(true);
        setLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [signIn, attempt]);

  const modelEntries = Object.entries(data?.copilotModels ?? {});
  const shortcuts: readonly Shortcut[] = [
    {
      title: "Run activity",
      description: "Monitor in-flight runs, queued slots, and resumable stopped runs.",
      href: "/runs",
      visible: !readOnly,
    },
    {
      title: "Start a run",
      description: "Inspect or submit governed analysis runs against configured pathway caps.",
      href: "/start",
      visible: !readOnly,
    },
    {
      title: "Workspace home",
      description: "Return to the signed-in executive destination hub.",
      href: "/workspace",
      visible: signIn && mode === "live" && !readOnly,
    },
    {
      title: "Signal settings & desk",
      description: "Manage credit news feeds and watchlist coverage on the Signal desk.",
      href: "/signal",
      visible: signal && !readOnly,
    },
  ];

  return (
    <div className="cs-ops-page">
      <header className="cs-ops-header">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="cs-ops-pill cs-ops-pill-accent">
              <Sliders04 aria-hidden className="size-3.5" />
              <span>Governance &amp; Runtime</span>
            </span>
            <span className="cs-ops-pill">{runtimeModeLabel(mode, readOnly)}</span>
          </div>
          <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Admin console</h1>
          <p className="reading-copy text-small text-[var(--cs-ink-secondary)]">
            Live runtime posture, spending ceilings, and model routing read directly from the Credit
            OS service.
          </p>
        </div>
      </header>

      {signIn && mode === "live" && !readOnly && <MarketFileShortcut />}

      {readOnly && (
        <InlineLimitation tone="warning" label="Read-only preview">
          This preview serves static reports without a writable run-start engine. Run submission and
          profile elevation are disabled.
        </InlineLimitation>
      )}

      {error && (
        <CleanErrorState
          title="Runtime context could not be loaded"
          description="Check that the Credit OS service is reachable, then try again."
          onRetry={reload}
          isRetrying={loading}
        />
      )}

      <section aria-label="Runtime posture" className="cs-ops-card">
        <h2 className="mb-3 text-h4 font-semibold text-[var(--cs-ink)]">Runtime posture</h2>
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Execution mode</dt>
            <dd className="text-body font-semibold text-[var(--cs-ink)]">
              {runtimeModeLabel(mode, readOnly)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Sign-in enforcement</dt>
            <dd className="text-body font-semibold text-[var(--cs-ink)]">
              {signIn ? "Session & role gate active" : "Local open workspace"}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Signal desk</dt>
            <dd className="text-body font-semibold text-[var(--cs-ink)]">
              {signal && !readOnly ? "Hosted" : "Disabled"}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Run preparation access</dt>
            <dd className="text-body font-semibold text-[var(--cs-ink)]">
              {readOnly
                ? "Read-only"
                : !signIn
                  ? "Open (local mode)"
                  : loading
                    ? "Checking…"
                    : error && !data
                      ? "Status unavailable"
                      : data?.runAccess?.can_prepare
                        ? `Allowed (${data.runAccess.analyst_name ?? "Analyst"})`
                        : "Reader only"}
            </dd>
          </div>
        </dl>
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section aria-label="Pathway spending caps" className="cs-ops-card lg:col-span-7">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">Pathway USD caps</h2>
            <span className="text-caption text-[var(--cs-ink-muted)]">
              Authoritative server ceilings
            </span>
          </div>
          {loading && !data ? (
            <Skeleton lines={5} />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-small">
                <thead>
                  <tr className="border-b border-[var(--cs-border)] text-caption text-[var(--cs-ink-muted)]">
                    <th className="py-2 pr-3 font-medium">Pathway</th>
                    <th className="px-3 py-2 font-medium">Base modules</th>
                    <th className="py-2 pl-3 text-right font-medium">Spending cap</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--cs-border)]">
                  {Object.entries(PATHWAYS).map(([id, pathway]) => {
                    const moduleCount = drawnModules(pathway.modules).length;
                    const capText = formatCapUsd(data?.caps[id]);
                    return (
                      <tr key={id}>
                        <td className="py-2.5 pr-3 font-medium text-[var(--cs-ink)]">
                          {pathway.label}
                        </td>
                        <td className="cs-num px-3 py-2.5 font-mono text-[var(--cs-ink-secondary)]">
                          {id === "custom" ? "Analyst selection" : String(moduleCount)}
                        </td>
                        <td className="cs-num py-2.5 pl-3 text-right font-mono font-semibold text-[var(--cs-ink)]">
                          {id === "custom" && capText !== "Unavailable" ? `<= ${capText}` : capText}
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
          <section aria-label="Configured providers and models" className="cs-ops-card">
            <h2 className="mb-2 text-h4 font-semibold text-[var(--cs-ink)]">Configured models</h2>
            {loading && !data ? (
              <Skeleton lines={3} />
            ) : error && !data ? (
              <p className="text-small text-[var(--cs-ink-secondary)]">Status unavailable</p>
            ) : modelEntries.length > 0 ? (
              <ul className="flex flex-col divide-y divide-[var(--cs-border)]">
                {modelEntries.map(([provider, efforts]) => (
                  <li key={provider} className="cs-ops-row">
                    <span className="font-medium text-[var(--cs-ink)]">{provider}</span>
                    <span className="font-mono text-caption text-[var(--cs-ink-secondary)]">
                      {efforts.length > 0 ? efforts.join(", ") : "Standard"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-small text-[var(--cs-ink-secondary)]">
                Default service model routing is active (no explicit Copilot override list
                advertised by <code className="font-mono text-caption">/connected/context</code>).
              </p>
            )}
          </section>

          <section aria-label="Account and governance access" className="cs-ops-card-soft">
            <div className="mb-2 flex items-center gap-2">
              <ShieldTick aria-hidden className="size-4 text-[var(--cs-accent)]" />
              <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">
                Account &amp; passcode elevation
              </h2>
            </div>
            <AccountSentence signIn={signIn} />
          </section>
        </div>
      </div>

      <section aria-label="Governance shortcuts" className="flex flex-col gap-3">
        <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">Operations shortcuts</h2>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {shortcuts
            .filter((item) => item.visible)
            .map((item) => (
              <a key={item.href} href={item.href} className="cs-ops-dest">
                <div className="flex flex-col gap-1">
                  <span className="flex items-center gap-2 text-body font-semibold text-[var(--cs-ink)]">
                    <PlayCircle aria-hidden className="size-4 text-[var(--cs-accent)]" />
                    {item.title}
                  </span>
                  <span className="text-small text-[var(--cs-ink-secondary)]">
                    {item.description}
                  </span>
                </div>
                <ArrowRight aria-hidden className="size-5 shrink-0 text-[var(--cs-accent)]" />
              </a>
            ))}
        </div>
      </section>
    </div>
  );
}
