import type { ReactNode } from "react";
import { ArrowUpRight } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { Button } from "@/components/base/buttons/button";
import { StatusBadge } from "@/components/status/StatusBadge";
import { DesignReferenceNote } from "@/shell/DesignReferenceNote";
import { PageHeader } from "@/shell/PageHeader";
import { cx } from "@/utils/cx";
import { runAddress } from "../runAddress";
import type { ModelRun } from "../slice/types";
import { ShowSources, ShowSourcesSwitch } from "./ShowSources";

/** The Portfolio fit tab's label; the page's hidden heading takes its text from here. */
export const PORTFOLIO_FIT_LABEL = "Portfolio fit";

const TABS = [
  ["front", "Front page"],
  ["analysis", "Analysis"],
  ["statements", "Model"],
  ["portfolio-fit", PORTFOLIO_FIT_LABEL],
  ["limitations", "Limitations"],
] as const;

type ModelPage = (typeof TABS)[number][0];

/** The Forecast form draws the run's library tabs and the way back into the model. */
const FORECAST = "forecast";
export type ShellPage = ModelPage | typeof FORECAST;

const COUNT =
  "rounded-full border border-border-hairline bg-surface-subtle px-2 text-caption text-text-secondary";

const TAB =
  "flex items-center gap-2 -mb-px border-b-2 px-1 pb-3 text-sm font-semibold outline-focus focus-visible:outline-2 focus-visible:outline-offset-2";

/**
 * What a Model page draws inside the app's main: the design-reference note, breadcrumb, switch,
 * header, tabs, then the page. The note says the run is a saved sample, so the header carries no
 * Sample data badge to say it again.
 */
export function ModelShell({
  run,
  current,
  children,
}: {
  run: ModelRun;
  current: ShellPage;
  children: ReactNode;
}) {
  const base = runAddress(run.issuer, run.run);
  const { header, links } = run;
  /** A run with no forecast has no library tabs for its Forecast form, which draws the Model's. */
  const forecastTabs = current === FORECAST ? run.forecast?.tabs : undefined;
  return (
    <ShowSources>
      <div className="flex flex-col gap-5 p-8">
        <DesignReferenceNote />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <nav aria-label="Breadcrumb">
            <ol className="flex items-center gap-2 text-sm font-semibold text-text-tertiary">
              <li>
                <a href={links.library}>Library</a>
              </li>
              <li aria-hidden="true">/</li>
              <li>
                <a href={links.report}>{header.issuerName}</a>
              </li>
              <li aria-hidden="true">/</li>
              <li aria-current="page" className="text-text-primary">
                {current === FORECAST ? "Forecast" : "Financial model"}
              </li>
            </ol>
          </nav>
          {current !== FORECAST || run.forecast !== null ? <ShowSourcesSwitch /> : null}
        </div>
        <PageHeader
          as="h1"
          title={header.issuerName}
          badges={
            <>
              <Badge>{header.asOf}</Badge>
              <Badge>{header.purpose}</Badge>
              <StatusBadge set="Run states" state={header.state} />
            </>
          }
          actions={
            <Button
              href={current === FORECAST ? `${base}/front` : links.report}
              size="md"
              color={current === FORECAST ? "secondary" : "tertiary"}
            >
              {current === FORECAST ? "Open the financial model" : "Back to the report"}
            </Button>
          }
        />
        <nav aria-label="Pages" className="flex flex-wrap gap-4 border-b border-border-hairline">
          {forecastTabs !== undefined ? (
            forecastTabs.map((tab) => (
              <a
                key={tab.label}
                href={tab.href}
                aria-current={tab.current ? "page" : undefined}
                className={cx(
                  TAB,
                  tab.current
                    ? "border-action text-pastel-blue-ink"
                    : "border-transparent text-text-tertiary",
                )}
              >
                {tab.label}
                {tab.count === null ? null : <span className={COUNT}>{tab.count}</span>}
              </a>
            ))
          ) : (
            <>
              {TABS.map(([key, label]) => (
                <a
                  key={key}
                  href={`${base}/${key}`}
                  aria-current={key === current ? "page" : undefined}
                  className={cx(
                    TAB,
                    key === current
                      ? "border-action text-pastel-blue-ink"
                      : "border-transparent text-text-tertiary",
                  )}
                >
                  {label}
                  {key === "limitations" ? (
                    <span className={COUNT}>{run.limitations.count}</span>
                  ) : null}
                </a>
              ))}
              <a
                href={links.evidence}
                className={cx(TAB, "ml-auto border-transparent text-text-tertiary")}
              >
                Evidence
                <ArrowUpRight className="size-4" aria-hidden="true" />
              </a>
            </>
          )}
        </nav>
        {children}
      </div>
    </ShowSources>
  );
}
