import { BarChartSquare02, BookOpen01, PlayCircle, Signal01 } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { stamp } from "../pages/connected/runFigures";
import { TextLink } from "../pages/run/TextLink";
import { InlineLimitation } from "./Limitations";
import { useWorkspaceStats } from "./opsData";

export function LandingPage({ readOnly, signal }: { readOnly: boolean; signal: boolean }) {
  const stats = useWorkspaceStats(!readOnly);
  const readiness = [
    { label: "Published reports", value: stats.publishedCount },
    { label: "Active runs", value: stats.activeRuns, disabled: readOnly },
    { label: "Waiting in queue", value: stats.waitingRuns, disabled: readOnly },
    { label: "Recent stopped runs", value: stats.endedRuns, disabled: readOnly },
  ];
  const destinations = [
    {
      title: "Coverage terminal",
      description: "Compare spreads and yields across cohorts.",
      href: "/coverage",
      link: "Open Coverage",
      unavailable: false,
      icon: BarChartSquare02,
    },
    {
      title: "Run pipeline",
      description: "Monitor queued, active, and stopped runs.",
      href: "/runs",
      link: "Run activity",
      unavailable: readOnly && "Unavailable in preview",
      icon: PlayCircle,
    },
    {
      title: "Signal research desk",
      description: "Follow credit news, catalysts, and rating changes.",
      href: "/signal",
      link: "Open Signal",
      unavailable: (!signal || readOnly) && "Not hosted here",
      icon: Signal01,
    },
  ];
  const missingCount = stats.loaded ? "Unavailable" : "Loading…";

  return (
    <div className="cs-ops-page">
      <section
        aria-labelledby="landing-hero-title"
        className="cs-ops-card grid items-center gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,4fr)] lg:gap-8"
      >
        <div className="grid min-w-0 gap-4">
          <h1
            id="landing-hero-title"
            className="cs-heading font-display text-h1 text-balance text-text-primary"
          >
            Governed credit analysis, from primary filings to committee view
          </h1>
          <p className="reading-copy text-body text-text-secondary">
            Read issuer assessments, compare relative value, and prepare cost-capped runs with
            evidence tied to the source filings.
          </p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Button href="/">Open Library</Button>
            {!readOnly && (
              <Button href="/start" color="tertiary">
                Start run
              </Button>
            )}
          </div>
        </div>

        <section
          aria-label="Workspace readiness"
          className="grid min-w-0 gap-3 border-t border-border-hairline pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8"
        >
          <div className="grid gap-1">
            <h2 className="text-h4 font-semibold text-text-primary">Workspace readiness</h2>
            <p className="text-caption text-text-small-strong">
              {readOnly
                ? "Read-only preview · no live run queue"
                : stats.updated
                  ? `Activity updated ${stamp(stats.updated)}`
                  : "Connected service status"}
            </p>
          </div>
          <dl className="grid grid-cols-2 gap-2">
            {readiness.map(({ label, value, disabled }) => (
              <div key={label} className="cs-ops-kpi">
                <dt className="text-caption text-text-small-strong">{label}</dt>
                <dd className="text-body font-semibold text-text-primary">
                  {disabled ? (
                    "Disabled"
                  ) : value === null ? (
                    missingCount
                  ) : (
                    <span className="font-mono text-h2 tabular-nums">{value}</span>
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      </section>

      <section
        aria-label="Platform overview"
        className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]"
      >
        <article className="cs-ops-card flex flex-col justify-center gap-3">
          <BookOpen01 aria-hidden className="size-6 text-text-primary" />
          <h2 className="font-display text-h2 text-text-primary">Issuer library</h2>
          <p className="max-w-prose text-body text-text-secondary">
            Compare published credit assessments across runs and trace findings to their source.
          </p>
          <TextLink href="/" className="min-h-8 w-fit">
            Browse reports
          </TextLink>
        </article>
        <ul className="cs-ops-card divide-y divide-border-hairline">
          {destinations.map(({ title, description, href, link, unavailable, icon: Icon }) => (
            <li
              key={title}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0"
            >
              <div className="flex items-start gap-3">
                <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-text-primary" />
                <div>
                  <h2 className="text-body font-semibold text-text-primary">{title}</h2>
                  <p className="text-small text-text-small-strong">{description}</p>
                </div>
              </div>
              {unavailable ? (
                <span className="text-small text-text-small-strong">{unavailable}</span>
              ) : (
                <TextLink href={href} className="min-h-8">
                  {link}
                </TextLink>
              )}
            </li>
          ))}
        </ul>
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
