import {
  ArrowRight,
  BarChartSquare02,
  BookOpen01,
  PlayCircle,
  Signal01,
  Sliders04,
} from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { useWorkspaceStats } from "../../clean-sheet/opsData";
import { stamp } from "./runFigures";

const destinations = [
  {
    title: "Library",
    href: "/",
    description: "Read issuer reports and compare runs.",
    icon: BookOpen01,
  },
  {
    title: "Coverage",
    href: "/coverage",
    description: "Compare issuers against standing portfolios and cohort medians.",
    icon: BarChartSquare02,
  },
  {
    title: "Start a run",
    href: "/start",
    description: "View run setup. Analysts and Admins can prepare and submit runs.",
    icon: PlayCircle,
  },
  {
    title: "Signal",
    href: "/signal",
    description: "Follow credit news and issuer updates.",
    icon: Signal01,
  },
  {
    title: "Admin",
    href: "/admin",
    description: "Review active pathway caps, configured models, and governance posture.",
    icon: Sliders04,
  },
] as const;

function statDisplay(value: number | null, loaded: boolean): string {
  if (value !== null) return String(value);
  return loaded ? "Unavailable" : "Loading…";
}

export function Workspace({ signal, admin }: { signal: boolean; admin: boolean }) {
  const stats = useWorkspaceStats(true);

  return (
    <div className="cs-ops-page mx-auto w-full max-w-5xl">
      <header className="cs-ops-header">
        <div className="flex flex-col gap-1">
          <span className="cs-ops-pill cs-ops-pill-accent w-fit">Executive Desk</span>
          <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Workspace</h1>
          <p className="text-small text-[var(--cs-ink-secondary)]">
            Live publication and run posture across your Credit OS desk.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button href="/start">Start run</Button>
          <Button href="/runs" color="secondary">
            Run activity
          </Button>
        </div>
      </header>

      <section aria-label="Workspace status" className="cs-ops-card">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-h4 font-semibold text-[var(--cs-ink)]">Desk status</h2>
          <span className="text-caption text-[var(--cs-ink-muted)]">
            {stats.updated ? `Updated ${stamp(stats.updated)}` : "Connected service"}
          </span>
        </div>
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Published reports</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {statDisplay(stats.publishedCount, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Running</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {statDisplay(stats.activeRuns, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Waiting</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {statDisplay(stats.waitingRuns, stats.loaded)}
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-[var(--cs-ink-muted)]">Ended without a report</dt>
            <dd className="cs-num font-mono text-h3 font-semibold text-[var(--cs-ink)]">
              {statDisplay(stats.endedRuns, stats.loaded)}
            </dd>
          </div>
        </dl>
      </section>

      <nav aria-label="Workspace destinations">
        <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {destinations
            .filter(({ href }) => (signal || href !== "/signal") && (admin || href !== "/admin"))
            .map(({ title, href, description, icon: Icon }) => (
              <li key={href}>
                <a
                  href={href}
                  aria-label={title}
                  aria-describedby={`workspace-${title.replaceAll(" ", "-")}`}
                  className="cs-ops-dest h-full"
                >
                  <div className="flex min-w-0 items-start gap-3">
                    <span className="mt-0.5 inline-flex size-9 shrink-0 items-center justify-center rounded-[var(--cs-radius-control)] border border-[var(--cs-accent-edge)] bg-[var(--cs-accent-soft)] text-[var(--cs-accent)]">
                      <Icon aria-hidden className="size-4" />
                    </span>
                    <div className="min-w-0">
                      <span className="font-display text-h4 font-semibold text-[var(--cs-ink)]">
                        {title}
                      </span>
                      <p
                        id={`workspace-${title.replaceAll(" ", "-")}`}
                        className="mt-1 text-small text-[var(--cs-ink-secondary)]"
                      >
                        {description}
                      </p>
                    </div>
                  </div>
                  <ArrowRight
                    aria-hidden="true"
                    className="size-5 shrink-0 text-[var(--cs-accent)]"
                  />
                </a>
              </li>
            ))}
        </ul>
      </nav>
    </div>
  );
}
