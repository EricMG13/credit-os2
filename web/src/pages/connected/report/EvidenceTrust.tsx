import { StatsStrip } from "@/components/kit/StatsStrip";
import { periodLabel } from "@/utils/periodLabel";
import type { OutputEntry, PublishedRun, ScriptCheckRecord, Snapshot } from "../publishedReport";
import { lineIsHidden } from "./evidenceDrawn";
import { GapSummary } from "./EvidenceGaps";
import type { SourceGroup } from "./EvidenceSources";
import { sourceCoverage } from "./evidenceCoverage";
import { Tile } from "./overview/Tile";

const timelineRule =
  "relative before:absolute before:inset-y-0 before:left-4 before:border-l before:border-border-subtle";

// Clean-sheet table padding applies to the cell itself. Reserve the rail's gutter inside it.
const timelineGutter = "block pl-6";

type CoveragePeriods = ReturnType<typeof sourceCoverage>["timeline"];

function formatCoveragePeriodHeader(period: string | null): string {
  if (!period) return "Period not recorded";
  const match = /^Dated\s+(\d{4}-\d{2}-\d{2})$/i.exec(period.trim());
  if (match?.[1]) return `Dated ${periodLabel(match[1], { kind: "as-of" })}`;
  return period;
}

function CoveragePeriods({
  periods,
  label,
  ordered,
}: {
  periods: CoveragePeriods;
  label?: string;
  ordered?: boolean;
}) {
  if (periods.length === 0) return null;
  return (
    <>
      {label && (
        <tbody>
          <tr className="border-t border-border-hairline bg-surface-subtle">
            <th colSpan={3} className="px-4 py-2 font-medium text-text-small-strong">
              {label}
            </th>
          </tr>
        </tbody>
      )}
      {periods.map(({ period, documents }) => (
        <tbody key={JSON.stringify(period)} className="border-t border-border-hairline">
          <tr>
            <th
              scope="rowgroup"
              colSpan={3}
              className={`px-4 pb-1 pt-3 font-semibold wrap-anywhere ${ordered ? timelineRule : ""}`}
            >
              {ordered && (
                <span
                  aria-hidden="true"
                  className="absolute left-4 top-1/2 size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-text-secondary"
                />
              )}
              <span className={ordered ? timelineGutter : undefined}>
                {formatCoveragePeriodHeader(period)}
              </span>
            </th>
          </tr>
          {documents.map(({ type, supplied, required }) => (
            <tr key={JSON.stringify(type)}>
              <th
                scope="row"
                className={`px-4 pb-3 pt-1 align-top font-normal wrap-anywhere ${ordered ? timelineRule : ""}`}
              >
                <span className={ordered ? timelineGutter : undefined}>
                  {type ?? "Type not recorded"}
                </span>
              </th>
              <td className="px-4 pb-3 pt-1 text-right align-top font-mono tabular-nums">
                {supplied ?? (
                  <span className="font-sans text-text-small-strong">Supply not recorded</span>
                )}
              </td>
              <td className="px-4 pb-3 pt-1 text-right align-top">
                {required ?? (
                  <span className="text-text-small-strong">Requirement not recorded</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      ))}
    </>
  );
}

export function EvidenceTrust({
  run,
  entries,
  sources,
  checks,
  snapshot,
  module,
}: {
  run: PublishedRun;
  entries: OutputEntry[];
  sources: SourceGroup[];
  checks: ScriptCheckRecord[];
  snapshot: Snapshot;
  module?: string;
}) {
  const outcomes = checks
    .filter((check) => !module || check.module === module)
    .flatMap((check) => check.outcomes);
  const present = outcomes.filter((outcome) => outcome.status === "present").length;
  const ran = outcomes.filter(({ status }) => status !== "not checked" && status !== "present");
  const passed = ran.filter((outcome) => outcome.status === "agreed");
  const { timeline, namedOnly, unplaced } = sourceCoverage(sources, entries, module);
  const chips = Object.entries(snapshot.chips);
  const unlocated = entries.filter(
    (entry) =>
      (!module || entry.output.module === module) &&
      chips.some(
        ([key, citations]) =>
          key.startsWith(`${entry.output.id}:`) &&
          citations.some(
            (chip) =>
              chip.quote_found === false ||
              /not located|not found|could not be located/i.test(chip.reason ?? ""),
          ) &&
          !lineIsHidden(entry, Number(key.slice(key.lastIndexOf(":") + 1))),
      ),
  ).length;
  return (
    <>
      <GapSummary run={run} entries={entries} module={module} />
      <Tile span={12} label="Source coverage" title="Source coverage" className="cs-mod-card">
        <a
          href={`#evidence/sources${module ? `/${module}` : ""}`}
          className="inline-flex min-h-8 w-fit items-center text-small text-text-link underline underline-offset-2 max-[480px]:min-h-11"
        >
          View supplied files
        </a>
        {timeline.length + namedOnly.length + unplaced.length > 0 ? (
          <div className="overflow-x-auto rounded-ds-md border border-border-hairline">
            <table className="w-full text-left text-small">
              <caption className="sr-only">Document coverage by period and type</caption>
              <thead className="bg-surface-subtle">
                <tr>
                  <th scope="col" className="px-4 py-2">
                    Document type
                  </th>
                  <th scope="col" className="px-4 py-2 text-right">
                    Supplied
                  </th>
                  <th scope="col" className="px-4 py-2 text-right">
                    Required
                  </th>
                </tr>
              </thead>
              <CoveragePeriods periods={timeline} ordered />
              <CoveragePeriods periods={namedOnly} label="Periods without comparable dates" />
              <CoveragePeriods
                periods={unplaced}
                label={timeline.length > 0 ? "Periods outside the timeline" : undefined}
              />
            </table>
          </div>
        ) : (
          <p className="text-small text-text-small-strong">
            No document coverage recorded for this selection.
          </p>
        )}
      </Tile>
      <Tile span={12} label="Checks" title="Checks" className="cs-mod-card">
        <StatsStrip
          label="Check totals"
          stats={[
            {
              label: "Checks passed",
              value: ran.length
                ? `${String(passed.length)} of ${String(ran.length)}`
                : present
                  ? "None recomputed"
                  : "No checks run",
            },
            ...(present ? [{ label: "columns present", value: String(present) }] : []),
          ]}
        />
        {unlocated > 0 && (
          <p className="text-small text-text-small-strong">
            {unlocated}{" "}
            {unlocated === 1
              ? "handoff with an unlocated Basis"
              : "handoffs with an unlocated Basis"}
          </p>
        )}
        <a
          href={`#evidence/checks${module ? `/${module}` : ""}`}
          className="inline-flex min-h-8 w-fit items-center text-small text-text-link underline underline-offset-2 max-[480px]:min-h-11"
        >
          Review checks
        </a>
      </Tile>
    </>
  );
}
