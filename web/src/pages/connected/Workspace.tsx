import { BarChartSquare02, BookOpen01, PlayCircle, Signal01, Sliders04 } from "@untitledui/icons";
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

function DeskCount({ value, loaded }: { value: number | null; loaded: boolean }) {
  if (value !== null) return <span className="font-mono text-h2 tabular-nums">{value}</span>;
  return loaded ? "Unavailable" : "Loading…";
}

export function Workspace({ signal, admin }: { signal: boolean; admin: boolean }) {
  const stats = useWorkspaceStats(true);
  // Exactly one optional destination makes four cards. With three or five,
  // a narrow desk gives the Library the first row and pairs the other cards.
  const cardWidth =
    signal !== admin
      ? "@[74rem]:basis-1/5"
      : "@[37rem]:first:basis-full @[56rem]:basis-[30%] @[56rem]:first:basis-[30%]";

  return (
    <div className="cs-ops-page mx-auto w-full max-w-[96rem]">
      <header className="cs-ops-header">
        <div className="flex flex-col gap-1">
          <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Workspace</h1>
          <p className="text-small text-text-small-strong">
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
          <span className="text-caption text-text-small-strong">
            {stats.updated ? `Updated ${stamp(stats.updated)}` : "Connected service"}
          </span>
        </div>
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="cs-ops-kpi">
            <dt className="text-caption text-text-small-strong">Published reports</dt>
            <dd className="text-body font-semibold text-text-primary">
              <DeskCount value={stats.publishedCount} loaded={stats.loaded} />
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-text-small-strong">Running</dt>
            <dd className="text-body font-semibold text-text-primary">
              <DeskCount value={stats.activeRuns} loaded={stats.loaded} />
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-text-small-strong">Waiting</dt>
            <dd className="text-body font-semibold text-text-primary">
              <DeskCount value={stats.waitingRuns} loaded={stats.loaded} />
            </dd>
          </div>
          <div className="cs-ops-kpi">
            <dt className="text-caption text-text-small-strong">Ended without a report</dt>
            <dd className="text-body font-semibold text-text-primary">
              <DeskCount value={stats.endedRuns} loaded={stats.loaded} />
            </dd>
          </div>
        </dl>
      </section>

      <nav aria-label="Workspace destinations" className="@container">
        <ul className="flex flex-wrap gap-3">
          {destinations
            .filter(({ href }) => (signal || href !== "/signal") && (admin || href !== "/admin"))
            .map(({ title, href, description, icon: Icon }) => (
              <li key={href} className={`min-w-0 grow basis-full @[37rem]:basis-2/5 ${cardWidth}`}>
                <a
                  href={href}
                  aria-label={title}
                  aria-describedby={`workspace-${title.replaceAll(" ", "-")}`}
                  className="cs-ops-dest h-full items-start"
                >
                  <div className="flex w-full min-w-0 items-start gap-3">
                    <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-text-primary" />
                    <div className="min-w-0 flex-1">
                      <span className="font-display text-h4 font-semibold text-[var(--cs-ink)]">
                        {title}
                      </span>
                      <p
                        id={`workspace-${title.replaceAll(" ", "-")}`}
                        className="mt-1 text-small text-text-small-strong"
                      >
                        {description}
                      </p>
                    </div>
                  </div>
                </a>
              </li>
            ))}
        </ul>
      </nav>
    </div>
  );
}
