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
    description: "Review configured pathways, models, and governance posture.",
    icon: Sliders04,
  },
] as const;

function DeskCount({ value }: { value: number | null | undefined }) {
  if (value == null) return value === null ? "Unavailable" : "Loading…";
  return <span className="text-h2 tabular-nums">{value}</span>;
}

export function WorkspaceStatus({
  readOnly = false,
  className,
  countsClassName,
}: {
  readOnly?: boolean;
  className: string;
  countsClassName: string;
}) {
  const stats = useWorkspaceStats(!readOnly);
  const counts = [
    { label: "Published reports", value: stats.publishedCount },
    ...(readOnly
      ? []
      : [
          { label: "Running", value: stats.activeRuns },
          { label: "Waiting", value: stats.waitingRuns },
          { label: "Ended without a report", value: stats.endedRuns },
        ]),
  ];
  return (
    <section aria-label="Workspace status" className={className}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-h4 font-semibold text-text-primary">Desk status</h2>
        {stats.activityUnavailable && (
          <span className="text-caption text-text-small-strong">Run activity unavailable</span>
        )}
        {stats.updated && (
          <time
            dateTime={stats.updated}
            title={stats.updated}
            className="text-caption text-text-small-strong tabular-nums"
          >
            {`Activity updated ${stamp(stats.updated)}`}
          </time>
        )}
      </div>
      <dl className={countsClassName}>
        {counts.map(({ label, value }) => (
          <div key={label} className="cs-ops-kpi">
            <dt className="text-caption text-text-small-strong">{label}</dt>
            <dd className="text-body font-semibold text-text-primary">
              <DeskCount value={value} />
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function Workspace({ signal, admin }: { signal: boolean; admin: boolean }) {
  // Exactly one optional destination makes four cards. With three or five,
  // a narrow desk gives the Library the first row and pairs the other cards.
  const cardWidth =
    signal !== admin
      ? "@[74rem]:basis-1/5"
      : "@[37rem]:first:basis-full @[56rem]:basis-[30%] @[56rem]:first:basis-[30%]";

  return (
    <div className="cs-ops-page mx-auto w-full max-w-[96rem]">
      <header className="cs-ops-header">
        <h1 className="cs-heading font-display text-h1 text-[var(--cs-ink)]">Workspace</h1>
        <Button href="/runs" color="secondary">
          Run activity
        </Button>
      </header>

      <WorkspaceStatus
        className="cs-ops-card"
        countsClassName="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
      />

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
