import { useState } from "react";
import { Badge } from "@/components/base/badges/badges";
import { StatsStrip } from "@/components/kit/StatsStrip";
import { moduleName } from "../api";
import {
  evidencePath,
  readerText,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import type { ReportView } from "../reportView";
import { unfilledRowsOf } from "./moduleSlotRows";
import { richParts } from "../richText";
import { undrawnGaugeFigures } from "./overview/creditGaugeData";
import { Tile } from "./overview/Tile";
import { handoffName } from "./evidenceLabels";
import {
  gapCounts,
  readGaps,
  registerGapRows,
  type GapReaderRow,
  type GapReaderSeverity,
  type RegisterGapRow,
} from "./gapReader";
import { PublishedSource } from "./PublishedTrace";

export {
  collectGaps,
  gapSeverity,
  hasRecordedGap,
  untitledGaps as untitledGapRows,
} from "./gapReader";

const SEVERITIES = ["Critical", "Material", "Minor", "Scope limit"] as const;
type Severity = GapReaderSeverity;
const SEVERITY_STYLE = {
  Critical: { ink: "text-error-text", mark: "bg-error-mark" },
  Material: { ink: "text-pastel-amber-ink", mark: "bg-pastel-amber-ink" },
  Minor: { ink: "text-pastel-grey-ink", mark: "bg-pastel-grey-ink" },
  "Scope limit": { ink: "text-pastel-blue-ink", mark: "bg-pastel-blue-ink" },
} as const;

const rowsOf = (entries: OutputEntry[], module?: string) =>
  registerGapRows(readGaps(entries, { module }));

function ordered(items: RegisterGapRow[]) {
  const rank = ({ severity }: RegisterGapRow) => SEVERITIES.indexOf(severity);
  return [...items].sort((left, right) => rank(left) - rank(right));
}

export function GapCounts({ items }: { items: RegisterGapRow[] }) {
  const counts = gapCounts(items);
  return (
    <StatsStrip
      label="Gaps by severity"
      stats={SEVERITIES.map((label) => ({
        label,
        value: String(counts[label]),
        valueClassName: counts[label] > 0 ? SEVERITY_STYLE[label].ink : "text-text-small-strong",
      }))}
    />
  );
}

function SeverityLabel({ severity }: { severity: Severity }) {
  return (
    <span className="inline-flex items-center gap-1.5 font-medium whitespace-nowrap text-text-primary">
      <span aria-hidden="true" className={`size-2 rounded-full ${SEVERITY_STYLE[severity].mark}`} />
      {severity}
    </span>
  );
}

function GapSource({ folder, item }: { folder: string; item: RegisterGapRow }) {
  const { entry, line, reason } = item;
  return (
    <PublishedSource
      href={evidencePath(folder, entry, line)}
      name={reason}
      linkLabel={`Show sources for ${reason}`}
    >
      Open handoff line
    </PublishedSource>
  );
}

const GAP_PREFIX_RE =
  /^(?:(?!(?:FY|CY)\d|Q[1-4]\b|H[12]\b|[369]M\b)(?:[A-Z]{1,4}-?\d+[a-z]?|CP-[A-Z0-9-]+(?:GAP-\d+)?|(?:[A-Z0-9]+-)*GAP-\d+)(?:\s*[·:—–:]|\s+-\s+)\s*|\[[^\]]+\]\s*)+/i;

function gapSummaryKey(reason: string, pathway?: string | null): string {
  const plain = reason.replace(/\*\*|__|`/g, "").trim();
  const withoutPrefix = plain.replace(GAP_PREFIX_RE, "");
  return readerText(withoutPrefix, pathway)
    .replace(/\*\*|__|`/g, "")
    .replace(/[.;:,]+$/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function highestGaps(items: RegisterGapRow[], pathway?: string | null) {
  const groups = new Map<string, { item: RegisterGapRow; count: number }>();
  for (const item of ordered(items)) {
    const key = gapSummaryKey(item.reason, pathway);
    const existing = groups.get(key);
    if (existing) existing.count += 1;
    else groups.set(key, { item, count: 1 });
  }
  return Array.from(groups.values()).slice(0, 5);
}

type GapProps = {
  run: PublishedRun;
  entries: OutputEntry[];
  module?: string;
  snapshot?: Snapshot;
  view?: ReportView;
};

export function GapSummary({ run, entries, module }: GapProps) {
  const items = rowsOf(entries, module);
  const highest = highestGaps(items, run.pathway);
  return (
    <Tile span={12} label="Gaps summary" title="Highest gaps" className="cs-mod-card">
      <GapCounts items={items} />
      {highest.length > 0 ? (
        <ol className="divide-y divide-border-hairline">
          {highest.map(({ item, count }) => {
            const { entry, line, reason, severity } = item;
            return (
              <li
                key={`${entry.output.id}:${String(line)}`}
                data-trace-item
                className="flex min-w-0 items-start gap-3 py-2 text-small"
              >
                <span className="w-28 shrink-0">
                  <SeverityLabel severity={severity} />
                </span>
                <span className="min-w-0 flex-1 wrap-anywhere text-text-primary">
                  {richParts(readerText(reason, run.pathway))}
                </span>
                {count > 1 && (
                  <Badge size="sm" color="gray" className="shrink-0">
                    {`×${String(count)}`}
                  </Badge>
                )}
                <GapSource folder={run.folder} item={item} />
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="text-small text-text-small-strong">No gaps recorded.</p>
      )}
    </Tile>
  );
}

type GapFilter = { severity: Severity; module: string };

function GapGrid({
  items,
  modules,
  filter,
  onFilter,
  pathway,
}: {
  items: RegisterGapRow[];
  modules: string[];
  filter: GapFilter | null;
  onFilter: (filter: GapFilter | null) => void;
  pathway?: string | null;
}) {
  return (
    <div className="overflow-x-auto rounded-ds-md border border-border-hairline">
      <table className="w-full text-left text-small">
        <caption className="sr-only">Gap counts by severity and module</caption>
        <thead className="bg-surface-subtle">
          <tr>
            <th scope="col" className="px-4 py-2">
              Module
            </th>
            {SEVERITIES.map((severity) => (
              <th key={severity} scope="col" className="px-4 py-2 text-right">
                {severity}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {modules.map((id) => {
            const name = moduleName(id, pathway);
            const counts = gapCounts(items.filter((row) => row.module === id));
            return (
              <tr key={id} className="border-t border-border-hairline">
                <th scope="row" className="px-4 py-2 font-medium">
                  {name}
                </th>
                {SEVERITIES.map((severity) => {
                  const active = filter?.severity === severity && filter.module === id;
                  return (
                    <td key={severity} className="px-3 text-right font-mono tabular-nums">
                      <button
                        type="button"
                        aria-label={`${name}, ${severity}: ${String(counts[severity])}`}
                        aria-pressed={active}
                        className="min-h-8 min-w-8 rounded-ds-sm px-1 text-text-link hover:bg-surface-selected focus-visible:outline-2 focus-visible:outline-focus aria-pressed:bg-surface-selected"
                        onClick={() => {
                          onFilter(active ? null : { module: id, severity });
                        }}
                      >
                        {counts[severity]}
                      </button>
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const GAP_COLUMNS = ["Severity", "Gap", "Module", "Area", "Trace"];

function GapLedger({
  run,
  items,
  unfilled,
}: {
  run: PublishedRun;
  items: RegisterGapRow[];
  unfilled: readonly GapReaderRow[];
}) {
  if (!items.length && !unfilled.length)
    return <p className="text-small text-text-small-strong">No gaps for this selection.</p>;
  return (
    <div className="overflow-x-auto rounded-ds-md border border-border-hairline">
      <table className="w-full text-left text-small">
        <caption className="sr-only">Recorded gaps</caption>
        <thead className="bg-surface-subtle">
          <tr>
            {GAP_COLUMNS.map((column) => (
              <th key={column} scope="col" className="px-4 py-2">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const { entry, line, reason, severity, affected, area } = item;
            return (
              <tr
                key={`${entry.output.id}:${String(line)}`}
                data-trace-item
                className="border-t border-border-hairline align-top"
              >
                <td className="px-4 py-3">
                  <SeverityLabel severity={severity} />
                </td>
                <th scope="row" className="px-4 py-3 font-medium">
                  {richParts(readerText(reason, run.pathway))}
                </th>
                <td className="px-4 py-3">{handoffName(entry, run.pathway)}</td>
                <td className="px-4 py-3">
                  {(area ?? affected) ? readerText(area ?? affected ?? "", run.pathway) : "—"}
                </td>
                <td className="px-4 py-2">
                  <GapSource folder={run.folder} item={item} />
                </td>
              </tr>
            );
          })}
          {unfilled.map(({ module, reason, dedupKey }) => (
            <tr key={dedupKey} className="border-t border-border-hairline align-top">
              <td className="px-4 py-3">—</td>
              <th scope="row" className="px-4 py-3 font-medium">
                {reason}
              </th>
              <td className="px-4 py-3">{moduleName(module, run.pathway)}</td>
              <td className="px-4 py-3">Unfilled slot</td>
              <td className="px-4 py-2">—</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModuleLimitations({ run, entries, module, view }: GapProps) {
  // The reader's `limitation` rows, and nothing read from a Limitations section here (§1.9.9).
  // With the run's view, the rows are the run's, the ones Overview's "N limitations" counts
  // (selected handoffs, blocked modules skipped, CP-8 dropped). The app always gives the view and
  // a run with its module table; without them (callers that give no run selection) each entry's
  // own passage is read instead.
  const selection = run.modules as PublishedRun["modules"] | undefined;
  const rows = readGaps(
    entries,
    view && selection
      ? { module, limitations: { view, run } }
      : { module, ownLimitations: { pathway: run.pathway } },
  ).filter((row) => row.kind === "limitation" && row.entry !== null);
  // One group per handoff: each limitation is drawn under, named by and linked to the one that wrote it.
  const handoffs = [...new Set(rows.map((row) => row.entry))];
  if (!rows.length) return null; // §1.9.6: nothing collected, nothing drawn
  return (
    <Tile span={12} label="Module limitations" title="Module limitations" className="cs-mod-card">
      {handoffs.map((entry) => {
        if (!entry) return null;
        const own = rows.filter((row) => row.entry === entry);
        return (
          <section
            key={entry.output.id}
            className="grid gap-1 border-t border-border-hairline pt-3"
          >
            <h4 className="font-medium text-text-primary">{handoffName(entry, run.pathway)}</h4>
            <ul className="grid gap-2">
              {own.map((row) => (
                <li
                  data-trace-item
                  key={row.dedupKey}
                  className="flex items-start gap-3 text-small"
                >
                  <span className="min-w-0 flex-1 wrap-anywhere text-text-small-strong">
                    {richParts(row.reason)}
                  </span>
                  {row.line !== null && (
                    <PublishedSource
                      href={evidencePath(run.folder, entry, row.line)}
                      name={`limitation at line ${String(row.line)}`}
                    >
                      Open handoff line
                    </PublishedSource>
                  )}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </Tile>
  );
}

/**
 * The gauge figures the module page's reader could not draw (G-5), each under the module that wrote
 * it, with the reason as the handoff and reader give it. Nothing draws while every figure was drawn.
 */
function UndrawnFigures({ run, entries, module }: GapProps) {
  const selected = entries.filter(
    (entry) => entry.selected && (!module || entry.output.module === module),
  );
  const figures = selected.flatMap(undrawnGaugeFigures);
  const held = new Map(figures.map((figure) => [figure.row.dedupKey, figure]));
  const rows = readGaps(selected, { module, unfilled: figures.map(({ row }) => row) }).filter(
    (row) => row.kind === "unfilled-slot",
  );
  const modules = [...new Set(rows.map((row) => row.module))];
  if (!modules.length) return null;
  return (
    <Tile span={12} label="Figures not drawn" title="Figures not drawn" className="cs-mod-card">
      {modules.map((id) => {
        const entry = selected.find((item) => item.output.module === id);
        return (
          <section key={id} className="grid gap-1 border-t border-border-hairline pt-3">
            <h4 className="font-medium text-text-primary">
              {entry ? handoffName(entry, run.pathway) : moduleName(id, run.pathway)}
            </h4>
            <ul className="grid gap-2">
              {rows
                .filter((row) => row.module === id)
                .map((row) => {
                  const figure = held.get(row.dedupKey);
                  const line = figure?.line;
                  return (
                    <li
                      data-trace-item
                      key={row.dedupKey}
                      className="flex items-start gap-3 text-small"
                    >
                      <span className="min-w-0 flex-1 wrap-anywhere text-text-small-strong">
                        {row.reason}
                      </span>
                      {entry && figure && line !== undefined && (
                        <PublishedSource
                          href={evidencePath(run.folder, entry, line)}
                          name={figure.label}
                        >
                          Open handoff line
                        </PublishedSource>
                      )}
                    </li>
                  );
                })}
            </ul>
          </section>
        );
      })}
    </Tile>
  );
}

export function EvidenceGaps({ run, entries, module, snapshot, view }: GapProps) {
  const [filter, setFilter] = useState<GapFilter | null>(null);
  const items = rowsOf(entries, module);
  // The module pages count their unfilled slots and never draw them; this ledger lists them.
  const unfilled = unfilledRowsOf(
    entries.filter(({ output }) => !module || output.module === module),
    run,
    view ?? ({ entries } as ReportView),
    snapshot ?? ({} as Snapshot),
  );
  const modules = [...new Set(entries.map(({ output }) => output.module))].filter(
    (id) => !module || id === module,
  );
  const shown = filter
    ? items.filter((row) => row.module === filter.module && row.severity === filter.severity)
    : items;
  return (
    <>
      <Tile span={12} label="Recorded gaps" title="Recorded gaps" className="cs-mod-card">
        <GapGrid
          items={items}
          modules={modules}
          filter={filter}
          onFilter={setFilter}
          pathway={run.pathway}
        />
        {filter && (
          <button
            type="button"
            onClick={() => {
              setFilter(null);
            }}
            className="w-fit min-h-8 rounded-ds-xs text-small text-text-link underline focus-visible:outline-2 focus-visible:outline-focus"
          >
            Clear gap filter
          </button>
        )}
        <GapLedger run={run} items={ordered(shown)} unfilled={filter ? [] : unfilled} />
      </Tile>
      <ModuleLimitations
        run={run}
        entries={entries}
        module={filter?.module ?? module}
        view={view}
      />
      <UndrawnFigures run={run} entries={entries} module={filter?.module ?? module} />
    </>
  );
}
