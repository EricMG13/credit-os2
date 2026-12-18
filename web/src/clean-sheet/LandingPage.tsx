import { BarChartSquare02, PlayCircle, Signal01 } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { WorkspaceStatus } from "../pages/connected/Workspace";
import { TextLink } from "../pages/run/TextLink";
import { InlineLimitation } from "./Limitations";

export function LandingPage({ readOnly, signal }: { readOnly: boolean; signal: boolean }) {
  const destinations = [
    {
      title: "Coverage",
      description: "Compare spreads and yields across cohorts.",
      href: "/coverage",
      icon: BarChartSquare02,
      available: true,
    },
    {
      title: "Run activity",
      description: "Monitor queued, active, and stopped runs.",
      href: "/runs",
      icon: PlayCircle,
      available: !readOnly,
    },
    {
      title: "Signal",
      description: "Follow credit news, catalysts, and rating changes.",
      href: "/signal",
      icon: Signal01,
      available: signal && !readOnly,
    },
  ];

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
            Platform overview
          </h1>
          <p className="reading-copy text-body text-text-secondary">
            {readOnly
              ? "Read published issuer assessments and compare relative value."
              : "Read issuer assessments, compare relative value, and prepare governed runs with evidence tied to the source filings."}
          </p>
          <div>
            <Button href="/">Open Library</Button>
          </div>
        </div>

        <WorkspaceStatus
          readOnly={readOnly}
          className="min-w-0 border-t border-border-hairline pt-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-8"
          countsClassName="grid grid-cols-2 gap-2"
        />
      </section>

      <nav aria-label="Platform destinations" className="cs-ops-card">
        <ul className="divide-y divide-border-hairline">
          {destinations
            .filter(({ available }) => available)
            .map(({ title, description, href, icon: Icon }) => (
              <li key={href} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                <Icon aria-hidden className="mt-1.5 size-5 shrink-0 text-text-primary" />
                <div>
                  <TextLink href={href} className="min-h-8">
                    {title}
                  </TextLink>
                  <p className="text-small text-text-small-strong">{description}</p>
                </div>
              </li>
            ))}
        </ul>
      </nav>

      {readOnly && (
        <InlineLimitation label="Preview mode">
          This session serves saved reports and Coverage. Live run activity and run submission
          require a writable Credit OS service.
        </InlineLimitation>
      )}
    </div>
  );
}
