import {
  ArrowRight,
  BarChartSquare02,
  BookOpen01,
  PlayCircle,
  ShieldTick,
  Signal01,
} from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { InlineLimitation } from "./Limitations";
import { useWorkspaceStats } from "./opsData";
import { stamp } from "../pages/connected/runFigures";

type Capability = {
  title: string;
  tag: string;
  description: string;
  href: string;
  cta: string;
  icon: typeof BookOpen01;
  enabled: boolean;
};

function readinessValue(value: number | null, loaded: boolean, fallback = "Unavailable"): string {
  if (value !== null) return String(value);
  return loaded ? fallback : "Loading…";
}

/**
 * Branded executive entry surface at `/landing` with live readiness counts and four platform
 * capability tiles.
 */
export function LandingPage({
  readOnly,
  signIn,
  signal,
}: {
  readOnly: boolean;
  signIn: boolean;
  signal: boolean;
}) {
  const stats = useWorkspaceStats(!readOnly);

  const capabilities: readonly Capability[] = [
    {
      title: "Issuer Library",
      tag: "Reports & Evidence",
      description:
        "Browse published credit assessments, compare sequential runs, and trace every figure to its source line.",
      href: "/",
      cta: "Browse reports",
      icon: BookOpen01,
      enabled: true,
    },
    {
      title: "Coverage RV Terminal",
      tag: "Relative Value",
      description:
        "Screen issuers against standing CLO and index cohorts with ruled cohort medians and spread comparisons.",
      href: "/coverage",
      cta: "Open Coverage",
      icon: BarChartSquare02,
      enabled: true,
    },
    {
      title: "Governed Run Pipeline",
      tag: "Capped Execution",
      description:
        "Prepare issuer filings through four intake steps with pre-flight readiness checks and explicit USD spending caps.",
      href: readOnly ? "/landing" : "/start",
      cta: readOnly ? "Unavailable in preview" : "Start run",
      icon: PlayCircle,
      enabled: !readOnly,
    },
    {
      title: "Signal Research Desk",
      tag: "Market Feed",
      description:
        "Track real-time credit catalysts, rating shifts, and issuer coverage feeds when Signal hosting is active.",
      href: signal && !readOnly ? "/signal" : "/landing",
      cta: signal && !readOnly ? "Open Signal" : "Not hosted here",
      icon: Signal01,
      enabled: signal && !readOnly,
    },
  ];

  return (
    <div className="cs-ops-page">
      <section aria-labelledby="landing-hero-title" className="cs-ops-hero">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex max-w-2xl flex-col gap-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex size-9 items-center justify-center rounded-[var(--cs-radius-control)] border border-[var(--cs-accent-edge)] bg-[var(--cs-surface)]">
                <img src="/symbol.svg" alt="" width="22" height="22" className="size-[22px]" />
              </span>
              <span className="cs-ops-pill cs-ops-pill-accent lg:hidden">
                <ShieldTick aria-hidden className="size-3.5" />
                <span>Credit OS Platform</span>
              </span>
              {readOnly && <span className="cs-ops-pill">Read-only preview</span>}
            </div>
            <h1
              id="landing-hero-title"
              className="cs-heading font-display text-h1 text-[var(--cs-ink)]"
            >
              Governed credit analysis, from primary filings to committee view.
            </h1>
            <p className="reading-copy text-body text-[var(--cs-ink-secondary)]">
              Inspect verified issuer reports, benchmark relative value across cohorts, and launch
              cost-capped analytical runs with full source provenance.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button href="/">Open Library</Button>
            {!readOnly && (
              <Button href="/start" color="secondary">
                Start run
              </Button>
            )}
            {signIn && (
              <Button href="/auth/start" color="secondary">
                Sign in
              </Button>
            )}
          </div>
        </div>
      </section>

      <section aria-label="Workspace readiness" className="cs-ops-card">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">Live workspace readiness</h2>
          <span className="text-caption text-[var(--cs-ink-muted)]">
            {readOnly
              ? "Read-only preview · no live run queue"
              : stats.updated
                ? `Activity updated ${stamp(stats.updated)}`
                : "Connected service status"}
          </span>
        </div>
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Published reports</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {readinessValue(stats.publishedCount, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Active runs</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {readOnly ? "Disabled" : readinessValue(stats.activeRuns, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Waiting in queue</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {readOnly ? "Disabled" : readinessValue(stats.waitingRuns, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Recent stopped runs</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {readOnly ? "Disabled" : readinessValue(stats.endedRuns, stats.loaded)}
            </dd>
          </div>
        </dl>
      </section>

      <section aria-label="Platform overview" className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {capabilities.map(({ title, tag, description, href, cta, icon: Icon, enabled }) => (
          <article key={title} className="cs-ops-card flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2.5">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex size-9 items-center justify-center rounded-[var(--cs-radius-control)] border border-[var(--cs-accent-edge)] bg-[var(--cs-accent-soft)] text-[var(--cs-accent)]">
                  <Icon aria-hidden className="size-4" />
                </span>
                <span className="cs-ops-pill lg:hidden">{tag}</span>
              </div>
              <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">{title}</h2>
              <p className="text-small text-[var(--cs-ink-secondary)]">{description}</p>
            </div>
            <div className="flex items-center justify-between border-t border-[var(--cs-border)] pt-3">
              {enabled ? (
                <a
                  href={href}
                  className="inline-flex min-h-8 items-center gap-1.5 text-small font-semibold text-[var(--cs-accent)] no-underline hover:underline"
                >
                  <span>{cta}</span>
                  <ArrowRight aria-hidden className="size-4" />
                </a>
              ) : (
                <span className="text-small text-[var(--cs-ink-muted)]">{cta}</span>
              )}
            </div>
          </article>
        ))}
      </section>

      {readOnly && (
        <InlineLimitation label="Preview mode">
          This session serves saved reports and Coverage in read-only mode. Run submission and
          governance controls require a writable Credit OS service.
        </InlineLimitation>
      )}
    </div>
  );
}
