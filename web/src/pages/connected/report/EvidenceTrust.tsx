import { StatsStrip } from "@/components/kit/StatsStrip";
import type { OutputEntry, PublishedRun, ScriptCheckRecord, Snapshot } from "../publishedReport";
import { lineIsHidden } from "./evidenceDrawn";
import { GapSummary } from "./EvidenceGaps";
import type { SourceGroup } from "./EvidenceSources";
import { sourceCoverage } from "./evidenceCoverage";
import { Tile } from "./overview/Tile";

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
  const ran = outcomes.filter((outcome) => outcome.status !== "not checked");
  const passed = ran.filter((outcome) => outcome.status === "agreed");
  const coverage = sourceCoverage(sources, entries, module);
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
          className="w-fit text-small text-text-link underline"
        >
          View supplied files
        </a>
        {coverage.length > 0 ? (
          <div className="overflow-x-auto rounded-ds-md border border-border-hairline">
            <table className="w-full text-left text-small">
              <caption className="sr-only">Document coverage by period and type</caption>
              <thead className="bg-surface-subtle">
                <tr>
                  <th scope="col" className="px-4 py-2">
                    Period
                  </th>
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
              <tbody>
                {coverage.map(({ period, type, supplied, required }) => (
                  <tr
                    key={JSON.stringify([period, type])}
                    className="border-t border-border-hairline"
                  >
                    <th scope="row" className="px-4 py-3 font-medium">
                      {period ?? "Period not recorded"}
                    </th>
                    <td className="px-4 py-3">{type ?? "Type not recorded"}</td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">{supplied}</td>
                    <td className="px-4 py-3 text-right">
                      {required ?? "Requirement not recorded"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-small text-text-secondary">
            No document coverage recorded for this selection.
          </p>
        )}
      </Tile>
      <Tile span={12} label="Checks" title="Checks" className="cs-mod-card">
        <StatsStrip
          label="Check totals"
          stats={[
            {
              label: "checks passed",
              value: ran.length
                ? `${String(passed.length)} of ${String(ran.length)}`
                : "No checks run",
            },
          ]}
        />
        {unlocated > 0 && (
          <p className="text-small text-text-secondary">
            {unlocated}{" "}
            {unlocated === 1
              ? "handoff with an unlocated Basis"
              : "handoffs with an unlocated Basis"}
          </p>
        )}
        <a
          href={`#evidence/checks${module ? `/${module}` : ""}`}
          className="w-fit text-small text-text-link underline"
        >
          Review checks
        </a>
      </Tile>
    </>
  );
}
