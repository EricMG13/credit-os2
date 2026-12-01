import { useState } from "react";
import { StatsStrip } from "@/components/kit/StatsStrip";
import { moduleName } from "../api";
import { readFinding } from "../ReportContent";
import {
  classifySections,
  evidencePath,
  readerText,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Table,
} from "../publishedReport";
import { richParts } from "../richText";
import { Tile } from "./overview/Tile";
import { handoffName } from "./evidenceLabels";
import { moduleFrame } from "./moduleFrameModel";
import { PublishedSource } from "./PublishedTrace";

export const SEVERITIES = ["Critical", "Material", "Minor", "Scope limit"] as const;
type Severity = (typeof SEVERITIES)[number];
type GapRecord = {
  line: number;
  title: string;
  severity: string | null;
  details: string;
  area: string | null;
};
type GapItem = { entry: OutputEntry; section: Section; gap: GapRecord };
type UntitledGap = { entry: OutputEntry; line: number };

const LEGACY_SEVERITIES: readonly [Severity, RegExp][] = [
  ["Critical", /\bcritical\b/i],
  ["Material", /\b(?:material|high)\b/i],
  ["Scope limit", /\b(?:scope|use limitation|use restriction|boundary|decision limitation)\b/i],
  ["Minor", /\b(?:minor|low|medium|none)\b/i],
];

export function gapSeverity(raw: string | null): Severity | null {
  return LEGACY_SEVERITIES.find(([, pattern]) => pattern.test(raw ?? ""))?.[0] ?? null;
}

const INLINE =
  /^(Critical|Material|High|Scope limit(?:ation)?|Scope|Use limitation|Use restriction|Boundary|Decision limitation|Minor|Medium|Low)(?: severity)?:\s*/i;
const SEVERITY_FIELD = /\bSeverity:\s*([^.\n]+)(?:\.|$)/i;
const BARE_ID = /^(?:[A-Z]{1,4}-?\d+[a-z]?|[A-Z0-9]+(?:-[A-Z0-9]+)+-\d+|G[A-Z]{5,})$/;
const EMPTY = /^(?:[-–—]|none|no|nil|n\/?a|n\.a\.|not stated)\.?$/i;
const hasWords = (value: string) => Boolean(value.trim()) && !EMPTY.test(value.trim());

function tableGapRecords(block: Table) {
  const rows: GapRecord[] = [];
  const untitled: number[] = [];
  const headers = block.headers.map((header) => header.trim().toLowerCase());
  if (headers.includes("earlier ref") && headers.includes("current ref")) return { rows, untitled };
  const severity = headers.findIndex((header) => /\bseverity\b/.test(header));
  const area = headers.findIndex((header) => /^(?:area|category|type)$/.test(header));
  const explicitTitle = headers.findIndex((header) => /^(?:gap )?title$/.test(header));
  const title =
    explicitTitle >= 0
      ? explicitTitle
      : headers.findIndex((header) =>
          /^(?:gap(?: or restriction| description)?|issue|item|shortfall|risk|missing(?: item)?)$/.test(
            header,
          ),
        );
  const description = headers.findIndex(
    (header, index) =>
      index !== title &&
      /^(?:what (?:is|was|could|cannot|remains) |description$|gap description$|(?:missing|unresolved) (?:data|evidence|item)$)/.test(
        header,
      ),
  );
  // Comparison and contextual tables may sit in Gaps without containing gap records.
  if (title < 0 && severity < 0 && description < 0) return { rows, untitled };
  for (const row of block.rows) {
    const cell = (index: number) => row.cells[index]?.trim() ?? "";
    const own = cell(title);
    const hasId = BARE_ID.test(own);
    const titleIndex = hasId || title < 0 ? description : title;
    const authored = cell(titleIndex);
    const rawSeverity = cell(severity) || null;
    // A published no-gap sentinel can still carry explanatory text in its other cells.
    if (/^(?:none|no|nil)\.?$/i.test(own) && !rawSeverity) continue;
    const prefix = rawSeverity === null ? INLINE.exec(authored) : null;
    const words = prefix ? authored.slice(prefix[0].length) : authored;
    if (!hasWords(words) || BARE_ID.test(words)) {
      if (row.cells.some(hasWords)) untitled.push(row.line);
      continue;
    }
    const typedArea =
      cell(area) ||
      (headers[severity] === "type / severity"
        ? rawSeverity?.match(/^(.+?)\s+[/]\s+/)?.[1]
        : undefined);
    rows.push({
      line: row.line,
      title: hasId ? `${own} · ${words}` : words,
      severity: rawSeverity ?? prefix?.[1] ?? null,
      area: hasWords(typedArea ?? "") ? (typedArea ?? null) : null,
      details: block.headers
        .flatMap((header, index) =>
          index !== titleIndex && index !== title && index !== severity && cell(index)
            ? [`${header}: ${cell(index)}`]
            : [],
        )
        .join("\n"),
    });
  }
  return { rows, untitled };
}

function proseGap(text: string, line: number): GapRecord | null {
  const { body } = readFinding(text);
  const written = body.trim().replace(/^[-*]\s+/, "");
  if (!hasWords(written)) return null;
  const prefix = INLINE.exec(written);
  const field = SEVERITY_FIELD.exec(written);
  const title = prefix
    ? written.slice(prefix[0].length)
    : field
      ? written.slice(0, field.index).trimEnd()
      : written;
  return hasWords(title)
    ? {
        line,
        title,
        details: written,
        severity: prefix?.[1] ?? field?.[1]?.trim() ?? null,
        area: null,
      }
    : null;
}

function gapRecords(blocks: Section["blocks"]) {
  const rows: GapRecord[] = [];
  const untitled: number[] = [];
  for (const block of blocks) {
    if (block.type === "text") {
      const gap = proseGap(block.text, block.line);
      if (gap) rows.push(gap);
    } else if (block.type === "table") {
      const parsed = tableGapRecords(block);
      for (const gap of parsed.rows) rows.push(gap);
      for (const line of parsed.untitled) untitled.push(line);
    }
  }
  return { rows, untitled };
}

export function hasRecordedGap(blocks: Section["blocks"]) {
  return gapRecords(blocks).rows.length > 0;
}

function gapSections(entry: OutputEntry) {
  return classifySections(entry.sections)
    .filter(({ role }) => role === "gaps")
    .map(({ section }) => ({ entry, section, parsed: gapRecords(section.blocks) }));
}

/** Every authored gap row, including alternate saved handoffs. */
export function collectGaps(entries: OutputEntry[], module?: string): GapItem[] {
  return entries
    .filter(({ output }) => !module || output.module === module)
    .flatMap(gapSections)
    .flatMap(({ entry, section, parsed }) => parsed.rows.map((gap) => ({ entry, section, gap })));
}

export function untitledGapRows(entries: OutputEntry[], module?: string): UntitledGap[] {
  return entries
    .filter(({ output }) => !module || output.module === module)
    .flatMap(gapSections)
    .flatMap(({ entry, parsed }) => parsed.untitled.map((line) => ({ entry, line })));
}

function tally(items: GapItem[]) {
  return items.reduce(
    (counts, { gap }) => {
      const severity = gapSeverity(gap.severity);
      if (severity) counts[severity] += 1;
      return counts;
    },
    { Critical: 0, Material: 0, Minor: 0, "Scope limit": 0 },
  );
}

function ordered(items: GapItem[]) {
  const rank = ({ gap }: GapItem) => {
    const severity = gapSeverity(gap.severity);
    return severity === null ? SEVERITIES.length : SEVERITIES.indexOf(severity);
  };
  return [...items].sort((left, right) => rank(left) - rank(right));
}

export function GapCounts({ items }: { items: GapItem[] }) {
  const counts = tally(items);
  return (
    <StatsStrip
      label="Gaps by severity"
      stats={SEVERITIES.map((label) => ({ label, value: String(counts[label]) }))}
    />
  );
}

function GapSource({ folder, item }: { folder: string; item: GapItem }) {
  const { entry, gap } = item;
  return (
    <PublishedSource
      href={evidencePath(folder, entry, gap.line)}
      name={gap.title}
      linkLabel={`Show sources for ${gap.title}`}
    >
      Open handoff line
    </PublishedSource>
  );
}

function highestGaps(items: GapItem[]) {
  const seen = new Set<string>();
  return ordered(items)
    .filter(({ gap }) => {
      const title = gap.title
        .replace(/^[A-Z]{1,4}-?\d+[a-z]? · /, "")
        .replace(/\s+/g, " ")
        .trim()
        .toLowerCase();
      if (gapSeverity(gap.severity) === null || seen.has(title)) return false;
      seen.add(title);
      return true;
    })
    .slice(0, 5);
}

type GapProps = { run: PublishedRun; entries: OutputEntry[]; module?: string };

export function GapSummary({ run, entries, module }: GapProps) {
  const items = collectGaps(entries, module);
  const highest = highestGaps(items);
  const unclassified = items.filter(({ gap }) => gapSeverity(gap.severity) === null).length;
  return (
    <Tile span={12} label="Gaps summary" title="Highest gaps" className="cs-mod-card">
      <GapCounts items={items} />
      {highest.length > 0 ? (
        <ol className="divide-y divide-border-hairline">
          {highest.map((item) => {
            const { entry, gap } = item;
            return (
              <li
                key={`${entry.output.id}:${String(gap.line)}`}
                className="flex min-w-0 items-start gap-3 py-2 text-small"
              >
                <span className="w-24 shrink-0 font-medium text-text-primary">
                  {gapSeverity(gap.severity)}
                </span>
                <span className="line-clamp-1 min-w-0 flex-1 wrap-anywhere text-text-primary">
                  {richParts(readerText(gap.title, run.pathway))}
                </span>
                <GapSource folder={run.folder} item={item} />
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="text-small text-text-secondary">
          {items.length ? "No ranked gaps recorded." : "No gaps recorded."}
        </p>
      )}
      {unclassified > 0 && (
        <p className="text-small text-text-secondary">{unclassified} with unclassified severity</p>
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
  items: GapItem[];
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
            const counts = tally(items.filter(({ entry }) => entry.output.module === id));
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

function GapLedger({ run, items }: { run: PublishedRun; items: GapItem[] }) {
  if (!items.length)
    return <p className="text-small text-text-secondary">No gaps for this selection.</p>;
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
            const { entry, gap } = item;
            return (
              <tr
                key={`${entry.output.id}:${String(gap.line)}`}
                className="border-t border-border-hairline align-top"
              >
                <td className="px-4 py-3">{gapSeverity(gap.severity) ?? "Unclassified"}</td>
                <th scope="row" className="px-4 py-3 font-medium">
                  {richParts(readerText(gap.title, run.pathway))}
                </th>
                <td className="px-4 py-3">{handoffName(entry, run.pathway)}</td>
                <td className="px-4 py-3">{gap.area ? readerText(gap.area, run.pathway) : "—"}</td>
                <td className="px-4 py-2">
                  <GapSource folder={run.folder} item={item} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ModuleLimitations({ run, entries, module }: GapProps) {
  const selected = entries.filter(
    (entry) => entry.selected && (!module || entry.output.module === module),
  );
  const limitations = selected.flatMap((entry) => {
    const frame = moduleFrame(entry, { typedTables: false, pathway: run.pathway });
    const blocks = frame.limitations?.blocks.filter((item) => item.type === "text") ?? [];
    const written = frame.summaryLimitation ? [...blocks, frame.summaryLimitation] : blocks;
    const notes = new Map<string, number>();
    for (const { text, line } of written) {
      const { body } = readFinding(text);
      if (body && !notes.has(body)) notes.set(body, line);
    }
    return notes.size ? [{ entry, notes }] : [];
  });
  return (
    <Tile span={12} label="Module limitations" title="Module limitations" className="cs-mod-card">
      {!limitations.length && (
        <p className="text-small text-text-secondary">
          No module limitations recorded for this selection.
        </p>
      )}
      {limitations.map(({ entry, notes }) => (
        <section key={entry.output.id} className="grid gap-1 border-t border-border-hairline pt-3">
          <h4 className="font-medium text-text-primary">{handoffName(entry, run.pathway)}</h4>
          <ul className="grid gap-2">
            {[...notes].map(([body, line]) => (
              <li key={line} className="flex items-start gap-3 text-small">
                <span className="min-w-0 flex-1 wrap-anywhere text-text-secondary">
                  {richParts(readerText(body, run.pathway))}
                </span>
                <PublishedSource
                  href={evidencePath(run.folder, entry, line)}
                  name={`limitation at line ${String(line)}`}
                >
                  Open handoff line
                </PublishedSource>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </Tile>
  );
}

export function EvidenceGaps({ run, entries, module }: GapProps) {
  const [filter, setFilter] = useState<GapFilter | null>(null);
  const items = collectGaps(entries, module);
  const modules = [...new Set(entries.map(({ output }) => output.module))].filter(
    (id) => !module || id === module,
  );
  const shown = filter
    ? items.filter(
        ({ entry, gap }) =>
          entry.output.module === filter.module && gapSeverity(gap.severity) === filter.severity,
      )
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
            className="w-fit rounded-ds-xs text-small text-text-link underline focus-visible:outline-2 focus-visible:outline-focus"
          >
            Clear gap filter
          </button>
        )}
        <GapLedger run={run} items={ordered(shown)} />
      </Tile>
      <ModuleLimitations run={run} entries={entries} module={filter?.module ?? module} />
    </>
  );
}
