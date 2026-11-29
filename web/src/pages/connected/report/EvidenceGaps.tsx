/* eslint-disable jsx-a11y/no-redundant-roles, jsx-a11y/no-interactive-element-to-noninteractive-role -- explicit table roles keep the table semantics when the parts are drawn as stacked blocks on a phone */
import { Button } from "@/components/base/buttons/button";
import { Badge } from "@/components/base/badges/badges";
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { StatsStrip } from "@/components/kit/StatsStrip";
import { STATUS_SETS } from "@/components/status/sets";
import { StatusShape } from "@/components/status/shapes";
import { FileSearch02 } from "@untitledui/icons";
import { moduleName } from "../api";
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
import { STACK } from "./evidenceKit";
import { handoffName } from "./evidenceLabels";

type GapRecord = {
  line: number;
  title: string;
  severity: string | null;
  details: string;
};
type GapItem = { entry: OutputEntry; section: Section; gap: GapRecord };

const SEVERITY_WORDS = ["High", "Material", "Medium", "Low", "Scope limit"] as const;
type CanonicalSeverity = (typeof SEVERITY_WORDS)[number];
const RANKED = ["High", "Medium", "Low"] as const;
type Ranked = (typeof RANKED)[number];
const SEVERITY_RANK: Readonly<Record<CanonicalSeverity, number>> = {
  High: 1,
  Material: 2,
  Medium: 3,
  Low: 4,
  "Scope limit": 5,
};
const INLINE_SEVERITY = /^(?:[-*]\s+)?(High|Material|Medium|Low|Scope limit):\s*(\S.*)$/is;

function canonicalOf(severity: string | null): CanonicalSeverity | null {
  const word = /^([A-Za-z]+(?:\s+[A-Za-z]+)*)(?:\s*\([^)]*\))?$/
    .exec((severity ?? "").trim())?.[1]
    ?.replace(/\s+/g, " ")
    .toLowerCase();
  return SEVERITY_WORDS.find((item) => item.toLowerCase() === word) ?? null;
}

function parseInlineSeverity(text: string): { severity: CanonicalSeverity; body: string } | null {
  const match = INLINE_SEVERITY.exec(text.trim());
  const severity = canonicalOf(match?.[1] ?? null);
  const body = match?.[2]?.trim();
  return severity && body ? { severity, body } : null;
}

function noGap(value: string | undefined) {
  return /^(?:none|no|nil|n\/a|n\.a\.)\.?$/i.test((value ?? "").trim());
}

function gapTitleIndex(headers: string[]) {
  const titleHeader = (header: string) =>
    !/severity/i.test(header) && !/^(?:id|gap id|reference|ref)$/i.test(header.trim());
  const titled = headers.findIndex(
    (header) => titleHeader(header) && /gap|missing|issue|item|shortfall|risk/i.test(header),
  );
  return titled >= 0 ? titled : Math.max(0, headers.findIndex(titleHeader));
}

const TEXT_GAP = "Gap recorded as text";
// A cell that is only an identifier ("G1", "GAP-12"): it names the row, it does not say the gap.
const BARE_ID = /^[A-Z]{1,4}-?\d+[a-z]?$/;

function tableGapRecords(block: Table): GapRecord[] {
  const severityIndex = block.headers.findIndex((header) => /severity/i.test(header));
  const idIndex = gapTitleIndex(block.headers);
  // Where the gap column holds ids, the words are in the first column beside it that is not a source.
  const wordsIndex = block.headers.findIndex(
    (header, index) =>
      index !== idIndex &&
      index !== severityIndex &&
      !/source|basis|reference|citation/i.test(header),
  );
  return block.rows.flatMap((row) => {
    const own = row.cells[idIndex]?.trim() ?? "";
    if (!own || noGap(own)) return [];
    const words = BARE_ID.test(own) ? (row.cells[wordsIndex]?.trim() ?? "") : "";
    const rawTitle = words ? `${own} · ${words}` : own;
    const rawSeverity = severityIndex < 0 ? null : row.cells[severityIndex]?.trim() || null;
    const inline = rawSeverity === null ? parseInlineSeverity(rawTitle) : null;
    const title = inline ? inline.body : rawTitle;
    const titleIndex = idIndex;
    return [
      {
        line: row.line,
        title,
        severity: rawSeverity ?? inline?.severity ?? null,
        details: block.headers
          .map((header, index) => ({ header, value: row.cells[index]?.trim() ?? "" }))
          .filter(
            ({ value }, index) =>
              value &&
              index !== titleIndex &&
              index !== severityIndex &&
              !(words && index === wordsIndex),
          )
          .map(({ header, value }) => `${header}: ${value}`)
          .join("\n"),
      },
    ];
  });
}

function gapRecords(blocks: Section["blocks"]): GapRecord[] {
  const records: GapRecord[] = [];
  for (const block of blocks) {
    if (block.type === "text") {
      const text = block.text.trim();
      if (text && !noGap(text)) {
        const inline = parseInlineSeverity(text);
        records.push({
          line: block.line,
          title: TEXT_GAP,
          severity: inline?.severity ?? null,
          details: inline ? inline.body : text,
        });
      }
      continue;
    }
    if (
      block.type !== "table" ||
      (block.headers.includes("Earlier ref") && block.headers.includes("Current ref"))
    )
      continue;
    for (const record of tableGapRecords(block)) records.push(record);
  }
  return records;
}

export function hasRecordedGap(blocks: Section["blocks"]) {
  return gapRecords(blocks).length > 0;
}

/** Every gap row the handoffs wrote, for one module or all. */
export function collectGaps(entries: OutputEntry[], module?: string): GapItem[] {
  return entries.flatMap((entry) => {
    if (module && entry.output.module !== module) return [];
    return classifySections(entry.sections)
      .filter(({ role }) => role === "gaps")
      .flatMap(({ section }) => gapRecords(section.blocks).map((gap) => ({ entry, section, gap })));
  });
}

const NONE = "No severity stated";
const NONE_KEY = "\u0000none";

type SeverityGroup = { key: string; label: string; rank: number; items: GapItem[] };

/**
 * Gaps by the severity they state. Words the page does not rank come first, each under its own
 * words in the order written; then High, Material, Medium, Low and Scope limit; then gaps with no
 * severity stated.
 */
function severityGroups(items: GapItem[]) {
  const groups = new Map<string, SeverityGroup>();
  for (const item of items) {
    const raw = item.gap.severity?.trim() || null;
    const canonical = canonicalOf(raw);
    const key = canonical ?? raw?.toLowerCase() ?? NONE_KEY;
    const rank = canonical ? SEVERITY_RANK[canonical] : raw ? 0 : 6;
    const group = groups.get(key) ?? {
      key,
      label: canonical ?? raw ?? NONE,
      rank,
      items: [],
    };
    group.items.push(item);
    groups.set(key, group);
  }
  return [...groups.values()]
    .map((group, order) => ({ group, order }))
    .sort((a, b) => a.group.rank - b.group.rank || a.order - b.order)
    .map(({ group }) => group);
}

function SeverityLabel({ label }: { label: string }) {
  if (RANKED.includes(label as Ranked))
    return (
      <span className="cs-severity-ink inline-flex items-center gap-1.5 text-small font-medium text-text-primary">
        <StatusShape shape={STATUS_SETS["Gap severity"][label as Ranked].shape} />
        {label}
      </span>
    );
  return label === NONE ? (
    <span className="text-text-tertiary">{label}</span>
  ) : (
    <span className="cs-severity-ink">{label}</span>
  );
}

/**
 * One count per severity word the gaps carry: High, Medium and Low when any gap states one of
 * those, every other word in canonical severity order, and the gaps that state none. A word no gap
 * carries (other than High/Medium/Low when one of those is present) is not drawn.
 */
export function GapCounts({ items }: { items: GapItem[] }) {
  const groups = severityGroups(items);
  const anyRanked = groups.some(({ label }) => RANKED.includes(label as Ranked));
  const present = new Set(groups.map(({ label }) => label));
  const stats = [
    ...groups.map(({ label, rank, items: rows }, order) => ({
      label,
      rank,
      order,
      value: String(rows.length),
    })),
    ...(anyRanked
      ? RANKED.filter((severity) => !present.has(severity)).map((severity) => ({
          label: severity,
          rank: SEVERITY_RANK[severity],
          order: -1,
          value: "0",
        }))
      : []),
  ]
    .sort((a, b) => a.rank - b.rank || a.order - b.order)
    .map(({ label, value }) => ({ label, value }));
  return <StatsStrip label="Gaps by severity" stats={stats} />;
}

function NoGaps({
  module,
  compact = false,
  pathway,
}: {
  module?: string;
  compact?: boolean;
  pathway?: string | null;
}) {
  const words = module
    ? `No module-written gaps for ${moduleName(module, pathway)}.`
    : "The module handoffs list no gaps.";
  if (compact)
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <FileSearch02 aria-hidden="true" className="size-5 flex-none text-text-tertiary" />
        <h4 className="text-small font-medium text-text-primary">No gaps recorded</h4>
        <p className="text-small text-text-secondary">{words}</p>
      </div>
    );
  return (
    <EmptyState className="py-5">
      <EmptyState.Header>
        <EmptyState.FeaturedIcon icon={FileSearch02} />
      </EmptyState.Header>
      <EmptyState.Content>
        <EmptyState.Title as="h3">No gaps recorded</EmptyState.Title>
        <EmptyState.Description>{words}</EmptyState.Description>
      </EmptyState.Content>
    </EmptyState>
  );
}

function GapLedger({
  run,
  items,
  detail,
}: {
  run: PublishedRun;
  items: GapItem[];
  detail: boolean;
}) {
  const headings = detail
    ? ["Gap", "Recorded detail", "Module", "Trace"]
    : ["Gap", "Module", "Trace"];
  return (
    <div
      role="region"
      aria-label="Gaps by severity group"
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="cs-mod-table-wrap min-w-0 overflow-x-auto rounded-ds-md border border-border-hairline"
    >
      <table role="table" className={STACK.table}>
        <caption className="sr-only">
          Gaps ordered by the severity words the page does not rank, as written, then High,
          Material, Medium, Low, Scope limit, then those with none stated
        </caption>
        <thead role="rowgroup" className={STACK.head}>
          <tr role="row">
            {headings.map((heading) => (
              <th key={heading} role="columnheader" scope="col" className="px-4 py-3 font-medium">
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        {severityGroups(items).map(({ key, label, items: rows }) => (
          <tbody role="rowgroup" key={key} className={STACK.body}>
            <tr role="row" className="border-t border-border-hairline bg-surface-subtle">
              <th
                role="rowheader"
                scope="rowgroup"
                colSpan={headings.length}
                className="px-4 py-2 text-left font-semibold max-md:block"
              >
                <span className="flex items-center gap-2">
                  <SeverityLabel label={label} />
                  <Badge size="sm" color="gray">
                    {String(rows.length)}
                  </Badge>
                </span>
              </th>
            </tr>
            {rows.map(({ entry, section, gap }) => (
              <tr role="row" key={`${entry.output.id}-${String(gap.line)}`} className={STACK.row}>
                <th
                  role="rowheader"
                  scope="row"
                  data-label={headings[0]}
                  className={`${STACK.cell} min-w-40 font-medium text-text-primary`}
                >
                  {
                    // With no detail column a text gap would be a row of the page's own label
                    // only: its words are the row.
                    !detail && gap.title === TEXT_GAP ? (
                      <span className="font-normal whitespace-pre-wrap text-text-secondary">
                        {richParts(readerText(gap.details, run.pathway))}
                      </span>
                    ) : (
                      readerText(gap.title || section.heading, run.pathway)
                    )
                  }
                </th>
                {detail && (
                  <td
                    role="cell"
                    data-label="Recorded detail"
                    className={`${STACK.cell} min-w-56 whitespace-pre-wrap text-text-secondary`}
                  >
                    {richParts(
                      readerText(gap.details || "No additional detail recorded.", run.pathway),
                    )}
                  </td>
                )}
                <td role="cell" data-label="Module" className={`${STACK.cell} text-text-secondary`}>
                  {handoffName(entry, run.pathway)}
                  {gap.severity && gap.severity.trim() !== label && (
                    <span className="mt-1 block text-text-tertiary">
                      Severity as written: {gap.severity.trim()}
                    </span>
                  )}
                </td>
                <td role="cell" data-label="Trace" className={`${STACK.cell} py-2`}>
                  <Button
                    href={evidencePath(run.folder, entry, gap.line)}
                    color="link-gray"
                    size="sm"
                    className="min-h-8 max-[480px]:min-h-11"
                  >
                    Open handoff line
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  );
}

const ORDER =
  "Ordered by severity as written: words the page does not rank first, then High, Material, Medium, Low, Scope limit, then none stated.";

/** What the block holds, as the caption under its title; the ordering rule only where a list follows it. */
const gapsNote = (lead: string, listed: boolean) => (listed ? `${lead} ${ORDER}` : lead);

function GapSectionTile({
  run,
  entries,
  module,
  label,
  lead,
  detail,
  compactEmpty = false,
}: {
  run: PublishedRun;
  entries: OutputEntry[];
  module?: string;
  label: string;
  lead: string;
  detail: boolean;
  compactEmpty?: boolean;
}) {
  const items = collectGaps(entries, module);
  return (
    <Tile
      span={12}
      label={label}
      className={
        compactEmpty && items.length === 0 ? "cs-mod-card gap-2 p-4 sm:p-4" : "cs-mod-card"
      }
      title={
        <>
          Gaps{" "}
          <span className="ml-1 text-small font-normal text-text-secondary">{items.length}</span>
        </>
      }
      kicker={compactEmpty && items.length === 0 ? undefined : gapsNote(lead, items.length > 0)}
    >
      {items.length === 0 ? (
        <NoGaps module={module} compact={compactEmpty} pathway={run.pathway} />
      ) : (
        <>
          <GapCounts items={items} />
          <GapLedger run={run} items={items} detail={detail} />
        </>
      )}
    </Tile>
  );
}

/** The Summary's gaps: the counts, then the list in severity order. */
export function GapSummary({
  run,
  entries,
  module,
}: {
  run: PublishedRun;
  entries: OutputEntry[];
  module?: string;
}) {
  return (
    <GapSectionTile
      run={run}
      entries={entries}
      module={module}
      label="Gaps summary"
      lead="What this run could not establish."
      detail={false}
      compactEmpty
    />
  );
}

/** The Gaps tab: the same counts and list with the detail each handoff recorded. */
export function EvidenceGaps({
  run,
  entries,
  module,
}: {
  run: PublishedRun;
  entries: OutputEntry[];
  module?: string;
}) {
  return (
    <GapSectionTile
      run={run}
      entries={entries}
      module={module}
      label="Gaps"
      lead="What this run could not establish, with the detail each handoff records."
      detail
    />
  );
}
