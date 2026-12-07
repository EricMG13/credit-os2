/* eslint-disable jsx-a11y/no-redundant-roles, jsx-a11y/no-interactive-element-to-noninteractive-role -- explicit table roles keep the table semantics when the parts are drawn as stacked blocks on a phone */
import { EmptyState } from "@/components/application/empty-state/empty-state";
import { Badge } from "@/components/base/badges/badges";
import { Check, Copy01, FileSearch02 } from "@untitledui/icons";
import { useEffect, useId, useRef, useState } from "react";
import { moduleName, type PublicOrigin, type SourceOrigin } from "../api";
import { citedSourcePages } from "../sourceFiles";
import {
  evidencePath,
  readerText,
  type NewsPackEvidence,
  type OutputEntry,
  type PublishedRun,
  type Snapshot,
} from "../publishedReport";
import {
  newsPackTokens,
  NewsPackVendorLink,
  validNewsPackLinks,
  type ResolvedNewsPackLink,
} from "./newsPackLinks";
import { GapText } from "@/pages/library/parts/GapText";
import { lineIsHidden } from "./evidenceDrawn";
import { cx } from "@/utils/cx";
import { AMOUNT, step } from "../visuals/signal/scales";
import { Legend, type LegendEntry } from "./leads/kit/marks/Legend";
import { STACK } from "./evidenceKit";
import { handoffName } from "./evidenceLabels";
import { Tile } from "./overview/Tile";

export type SourceGroup = { label: string; rows: PublishedRun["evidence"]["sources"] };
type SourceRow = SourceGroup["rows"][number];

// Literal class strings, so Tailwind generates each. Slots 1, 2 and 7 are not used on this page.
const TYPE_DOT = {
  3: "bg-category-3",
  4: "bg-category-4",
  5: "bg-category-5",
  6: "bg-category-6",
  8: "bg-category-8",
} as const;
type TypeSlot = keyof typeof TYPE_DOT;
const TYPE_TONE: Record<TypeSlot, `category-${TypeSlot}`> = {
  3: "category-3",
  4: "category-4",
  5: "category-5",
  6: "category-6",
  8: "category-8",
};
const SLOTS: readonly TypeSlot[] = [3, 4, 5, 6];

/**
 * The category slot of each distinct non-empty type word across all groups, unfiltered, in first
 * appearance: slots 3 to 6 in turn, then every further word shares slot 8 with its own word.
 */
function typeSlots(groups: readonly SourceGroup[]) {
  const slots = new Map<string, TypeSlot>();
  for (const { type } of groups.flatMap(({ rows }) => rows))
    if (type && !slots.has(type)) slots.set(type, SLOTS[slots.size] ?? 8);
  return slots;
}

const USED_LEGEND: LegendEntry = {
  kind: "square",
  tone: "amount-4",
  text: "Shade: the module count against the most-read file shown",
};

/** The id of one file's row: its place across the groups in the order they are given. */
export const sourceRowId = (index: number) => `evidence-source-${String(index)}`;

/** What the page found when a group holds no file: a statement of the check, not a judgement. */
const NO_FILES: Record<string, string> = {
  "Used by a module": "No supplied file is recorded as used by a module.",
  "Supplied, not used": "No supplied file is recorded as unused.",
  "Not recorded as used": "No supplied file lacks a record of its use.",
};

/**
 * A SHA-256 in a truncated single-line monospace measure with an accessible 1-click Copy button.
 * The text stays whole inside the `<code>` element so screen readers and tests see the full hash.
 */
function Hash({ value, name }: { value: string; name: string }) {
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");
  const timerRef = useRef<number | null>(null);
  const codeRef = useRef<HTMLElement>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const scheduleReset = () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      setStatus("idle");
      timerRef.current = null;
    }, 1500);
  };

  const selectHash = () => {
    const node = codeRef.current;
    if (!node) return;
    const selection = window.getSelection();
    if (!selection) return;
    const range = document.createRange();
    range.selectNodeContents(node);
    selection.removeAllRanges();
    selection.addRange(range);
  };

  const copy = async () => {
    const clipboard = (navigator as { clipboard?: { writeText?: (text: string) => Promise<void> } })
      .clipboard;
    if (typeof clipboard?.writeText === "function") {
      try {
        await clipboard.writeText(value);
        setStatus("copied");
        scheduleReset();
        return;
      } catch (error) {
        console.warn("Clipboard writeText failed; selecting hash for manual copy.", error);
      }
    } else {
      console.warn("Clipboard API unavailable for SHA-256 copy; selecting hash for manual copy.");
    }
    selectHash();
    setStatus("failed");
    scheduleReset();
  };

  return (
    <div className="flex min-w-0 items-center gap-2">
      <code
        ref={codeRef}
        title={value}
        className="inline-block max-w-[16ch] truncate font-mono text-text-tertiary"
      >
        {value}
      </code>
      <button
        type="button"
        onClick={() => {
          void copy();
        }}
        aria-label={`Copy SHA-256 for ${name}`}
        className="inline-flex min-h-8 shrink-0 cursor-pointer items-center gap-1 rounded-ds-xs border border-border-subtle bg-surface-card px-2 text-caption font-medium text-text-secondary transition-colors hover:bg-surface-subtle hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus max-[480px]:min-h-11"
      >
        {status === "copied" ? (
          <Check aria-hidden="true" className="size-3.5 text-text-primary" />
        ) : (
          <Copy01 aria-hidden="true" className="size-3.5" />
        )}
        <span>{status === "copied" ? "Copied" : status === "failed" ? "Copy failed" : "Copy"}</span>
      </button>
    </div>
  );
}

type Citation = {
  /** For a file-less citation: the supplied file whose name its label starts with (the longest such name). */
  owner?: string;
  sha: string | null;
  label: string;
  reason: string | null;
  entry: OutputEntry;
  line: number;
};

const NO_REASON = "No reason recorded";

/**
 * What the designated handoffs cite, from the given entries only (the snapshot holds other runs'
 * chips, and alternate handoffs are not the delivered ones). A citation that names a supplied file
 * belongs to that file's row; one that names no file but starts its label with a supplied file's
 * name is that file's ambiguous citation. Every other citation is kept apart, grouped by the
 * reason the chip recorded, as written, in the order first met. A page is shown as attested where
 * the bridge attests one and otherwise as the citation's own label.
 */
export function citationsByFile(snapshot: Snapshot, entries: OutputEntry[], names: Set<string>) {
  const byId = new Map(entries.map((entry) => [entry.output.id, entry]));
  const byFile = new Map<string, Citation[]>();
  const fileless: Citation[] = [];
  const unmatched = new Map<string, Citation[]>();
  for (const [key, chips] of Object.entries(snapshot.chips)) {
    const cut = key.lastIndexOf(":");
    const entry = byId.get(key.slice(0, cut));
    const line = Number(key.slice(cut + 1));
    if (!entry || !Number.isSafeInteger(line) || lineIsHidden(entry, line)) continue;
    const folder = entry.output.id.split("/")[0] ?? "";
    for (const chip of chips) {
      const label = citedSourcePages(folder, chip) ?? chip.label ?? "Cited, no page recorded";
      const cited = { sha: chip.sha256, label, reason: chip.reason, entry, line };
      if (chip.file && names.has(chip.file))
        byFile.set(chip.file, [...(byFile.get(chip.file) ?? []), cited]);
      else {
        const owner =
          chip.file === null
            ? [...names]
                .filter((name) => chip.label?.startsWith(`${name} `))
                .sort((a, b) => b.length - a.length)[0]
            : undefined;
        if (owner) fileless.push({ ...cited, owner, label: chip.label ?? label });
        else {
          const why = chip.reason ?? NO_REASON;
          unmatched.set(why, [...(unmatched.get(why) ?? []), cited]);
        }
      }
    }
  }
  return { byFile, fileless, unmatched };
}

type Cited = ReturnType<typeof citationsByFile>;

/** The citations of one source: same name, and the same hash where both record one; a different hash and an ambiguous name are kept and said. */
function citationsOf(cited: Cited, source: SourceRow) {
  const each = [
    ...(cited.byFile.get(source.name) ?? []).map(({ sha, label }) => ({
      label,
      sha,
      kind: !source.sha256 ? "unhashed" : !sha || sha === source.sha256 ? "same" : "different",
      note: null as string | null,
    })),
    ...cited.fileless
      .filter(({ owner }) => owner === source.name)
      .map(({ label, reason }) => ({
        label,
        sha: null,
        kind: "ambiguous",
        note: `Cited ambiguously: ${reason ?? NO_REASON}`,
      })),
  ]; // A filing is cited on many lines, mostly on the same few pages: one line per distinct citation,
  // in the order first met, with how many citations it stands for. Nothing is merged that differs.
  const distinct = new Map<string, (typeof each)[number] & { count: number }>();
  for (const item of each) {
    const key = JSON.stringify([item.label, item.kind, item.sha, item.note]);
    const held = distinct.get(key);
    if (held) held.count += 1;
    else distinct.set(key, { ...item, count: 1 });
  }
  return [...distinct.values()];
}

function UsedBy({
  source,
  group,
  largest,
}: {
  source: SourceRow;
  group: string;
  /** The most modules reading any shown file: the chip's shade is this file's count against it. */
  largest: number;
}) {
  if (source.readBy.length === 0)
    return (
      <GapText>
        {group === "Supplied, not used" ? "Not read by any module" : "Use not recorded"}
      </GapText>
    );
  return (
    <span
      data-part="used-by-count"
      style={{ backgroundColor: step(source.readBy.length / largest, AMOUNT) }}
      className="inline-flex min-w-6 justify-center rounded-ds-xs border border-scale-amount-edge px-1.5 font-mono text-small text-text-primary tabular-nums"
    >
      {source.readBy.length}
    </span>
  );
}

function SourceTable({
  group,
  cited,
  scope,
  pathway,
  places,
  rowTarget,
  slots,
  largest,
}: {
  group: SourceGroup;
  cited: Cited;
  scope?: string;
  pathway?: string | null;
  /** Each file's place across all groups, for its row's address. */
  places: Map<SourceRow, number>;
  rowTarget?: number;
  slots: ReadonlyMap<string, TypeSlot>;
  largest: number;
}) {
  const headings = [
    "File",
    "Type",
    "Document date",
    scope ? `Cited in ${moduleName(scope, pathway)}` : "Cited as",
    "Used by",
    "SHA-256",
  ];
  return (
    <div className="grid min-w-0 gap-2">
      <h4 className="flex items-center gap-2 text-h4 font-medium text-text-primary">
        {group.label}{" "}
        <Badge size="sm" color="gray">
          {String(group.rows.length)}
        </Badge>
      </h4>
      {group.rows.length === 0 ? (
        <p className="text-small text-text-secondary">
          {NO_FILES[group.label] ?? "No file is listed in this group."}
        </p>
      ) : (
        <div
          role="region"
          aria-label={`${group.label}: files`}
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="cs-mod-table-wrap min-w-0 overflow-x-auto rounded-ds-md border border-border-hairline"
        >
          <table role="table" className={STACK.table}>
            <caption className="sr-only">{group.label}</caption>
            <thead role="rowgroup" className={STACK.head}>
              <tr role="row">
                {headings.map((heading) => (
                  <th
                    key={heading}
                    role="columnheader"
                    scope="col"
                    className="px-4 py-3 font-medium"
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody role="rowgroup" className={STACK.body}>
              {group.rows.map((source) => {
                const citations = citationsOf(cited, source);
                const place = places.get(source);
                const landed = place !== undefined && place === rowTarget;
                return (
                  <tr
                    role="row"
                    key={source.name}
                    id={place === undefined ? undefined : sourceRowId(place)}
                    tabIndex={-1}
                    aria-current={landed ? "true" : undefined}
                    className={`${STACK.row} outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus ${landed ? "bg-surface-selected" : ""}`}
                  >
                    <th
                      role="rowheader"
                      scope="row"
                      data-label={headings[0]}
                      className={`${STACK.cell} font-medium wrap-anywhere text-text-primary`}
                    >
                      {source.name}
                      {source.origin && <FetchedOrigin origin={source.origin} name={source.name} />}
                      {source.sourceWarning && (
                        <span className="mt-1 block font-normal text-warning-text">
                          {source.sourceWarning}
                        </span>
                      )}
                    </th>
                    <td
                      role="cell"
                      data-label={headings[1]}
                      className={`${STACK.cell} text-text-secondary`}
                    >
                      {source.type ? (
                        <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                          <span
                            aria-hidden="true"
                            data-part="type-dot"
                            className={cx(
                              "size-2 shrink-0 rounded-full",
                              TYPE_DOT[slots.get(source.type) ?? 8],
                            )}
                          />
                          {source.type}
                        </span>
                      ) : (
                        <GapText>Document type n.a.</GapText>
                      )}
                    </td>
                    <td
                      role="cell"
                      data-label={headings[2]}
                      className={`${STACK.cell} whitespace-nowrap text-text-secondary tabular-nums`}
                    >
                      {source.documentDate || <GapText>Document date n.a.</GapText>}
                    </td>
                    <td
                      role="cell"
                      data-label={headings[3]}
                      className={`${STACK.cell} text-text-secondary`}
                    >
                      {citations.length > 0 ? (
                        <ul className="grid gap-1.5">
                          {citations.map(({ label, sha, kind, note, count }, index) => (
                            <li key={`${String(index)}-${label}`} className="grid gap-0.5">
                              {count > 1 && (
                                <span className="order-last text-caption text-text-tertiary tabular-nums">
                                  {`${String(count)} citations`}
                                </span>
                              )}
                              {kind === "different" ? (
                                <>
                                  <span>{`Cited as ${label} under a different hash`}</span>
                                  <code className="font-mono text-mono wrap-anywhere text-text-tertiary">
                                    {sha}
                                  </code>
                                </>
                              ) : (
                                <>
                                  <span>{label}</span>
                                  {note !== null && (
                                    <span className="text-caption text-text-tertiary">{note}</span>
                                  )}
                                  {kind === "unhashed" && (
                                    <span className="text-caption text-text-tertiary">
                                      Matched by file name; the source has no hash
                                    </span>
                                  )}
                                </>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <GapText>
                          {scope
                            ? `No citation in ${moduleName(scope, pathway)} names this file`
                            : "No citation names this file"}
                        </GapText>
                      )}
                    </td>
                    <td
                      role="cell"
                      data-label={headings[4]}
                      className={`${STACK.cell} text-text-secondary`}
                    >
                      <UsedBy source={source} group={group.label} largest={largest} />
                    </td>
                    <td
                      role="cell"
                      data-label={headings[5]}
                      className={`${STACK.cell} font-mono text-mono wrap-anywhere text-text-tertiary`}
                    >
                      {source.sha256 ? (
                        <Hash value={source.sha256} name={source.name} />
                      ) : (
                        <GapText>No hash recorded</GapText>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const UNMATCHED = "Entries on handoff lines not attached to a supplied file";

function UnmatchedCitations({
  cited,
  folder,
  pathway,
}: {
  cited: Cited;
  folder: string;
  pathway?: string | null;
}) {
  const id = useId();
  const rows = [...cited.unmatched];
  if (rows.length === 0) return null;
  return (
    <div className="grid min-w-0 gap-2 rounded-ds-sm bg-surface-subtle p-3">
      <h4 id={id} className="text-small font-medium text-text-primary">
        {UNMATCHED}
      </h4>
      <p className="text-caption text-text-tertiary">Counted by the reason recorded, as written.</p>
      <ul aria-labelledby={id} className="grid gap-1 text-small text-text-secondary">
        {rows.map(([reason, list]) => {
          const first = list[0];
          return (
            <li key={reason} className="flex flex-wrap items-center gap-x-3">
              <span className="wrap-anywhere">
                {`${String(list.length)} · `}
                {readerText(reason, pathway)}
              </span>
              {first && (
                <a
                  href={evidencePath(folder, first.entry, first.line)}
                  className="inline-flex min-h-8 items-center text-text-link underline max-[480px]:min-h-11"
                >
                  {`First: ${handoffName(first.entry, pathway)}, line ${String(first.line)}`}
                </a>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * Where a file came from, of either kind. A file the start page fetched from the SEC: the filing,
 * its date, when it was fetched and the fetched bytes' SHA-256 (copyable, as the row's own), with
 * the address it was fetched from (ruling 2026-11-30-public-filings-at-run-start). A file Credit OS
 * wrote from publishers' answers: the provider, the as-of date, the fetch time and each answer's
 * address and SHA-256 (ruling 2026-12-02-free-market-sources). The written kind's `title` is
 * carried for the file's own header and is not drawn on Evidence.
 */
function FetchedOrigin({ origin, name }: { origin: SourceOrigin; name: string }) {
  return "kind" in origin ? (
    <WrittenFrom origin={origin} />
  ) : (
    <SecOrigin origin={origin} name={name} />
  );
}

/** "2026-12-02T04:00:00Z" as "2026-12-02 04:00 UTC"; any other text as it is. */
function utcMinutes(time: string): string {
  return time.replace(/^(\d{4}-\d\d-\d\d)T(\d\d:\d\d):\d\dZ$/, "$1 $2 UTC");
}

/** A file Credit OS wrote from publishers' answers: the as-of date, the fetch time and each answer. */
function WrittenFrom({ origin }: { origin: Extract<SourceOrigin, { kind: "written" }> }) {
  const fetched = utcMinutes(origin.fetchedAt);
  return (
    <div className="mt-1 grid gap-0.5 text-caption font-normal text-text-secondary">
      <span>{`Written from ${origin.provider} answers for as-of ${origin.asOf}, fetched ${fetched}`}</span>
      {origin.answers.map((answer, i) => (
        <span key={`${String(i)}-${answer.url}`} className="tabular-nums wrap-anywhere">
          {`${answer.url} · SHA-256 ${answer.sha256}`}
        </span>
      ))}
    </div>
  );
}

function SecOrigin({ origin, name }: { origin: PublicOrigin; name: string }) {
  const kind =
    origin.documentType === origin.form
      ? origin.form
      : `${origin.documentType} of the ${origin.form}`;
  const fetched = origin.fetchedAt.replace("T", " ").replace(/Z$/, " UTC");
  return (
    <div className="mt-1 grid gap-0.5 text-caption font-normal text-text-secondary">
      <span>{`Fetched from ${origin.provider} · ${kind} filed ${origin.filed}`}</span>
      <span className="tabular-nums">{`Filing ${origin.accession} · fetched ${fetched}`}</span>
      <div className="grid gap-0.5">
        <span>SHA-256 of the fetched file</span>
        <Hash value={origin.sha256} name={`the fetched file of ${name}`} />
      </div>
      <a
        href={origin.url}
        target="_blank"
        rel="noreferrer"
        className="w-fit wrap-anywhere text-text-link underline"
      >
        Open at the SEC (opens in a new tab)
      </a>
    </div>
  );
}

function citedNewsPackTokens(entries: readonly OutputEntry[]): Set<string> {
  const tokens = new Set<string>();
  for (const entry of entries) {
    if (entry.output.module !== "CP-NEWS" || entry.output.parseError) continue;
    for (const { blocks } of entry.sections) {
      for (const block of blocks) {
        if (block.type === "tableError") continue;
        const parts =
          block.type === "table"
            ? [...block.headers, ...block.rows.flatMap(({ cells }) => cells)]
            : [block.text ?? ""];
        for (const part of parts) {
          for (const token of newsPackTokens(part)) tokens.add(token);
        }
      }
    }
  }
  return tokens;
}

function VendorNewsSources({ links }: { links: ResolvedNewsPackLink[] }) {
  return (
    <div className="grid min-w-0 gap-2">
      <h4 className="flex items-center gap-2 text-h4 font-medium text-text-primary">
        Approved news pack vendor sources{" "}
        <Badge size="sm" color="gray">
          {String(links.length)}
        </Badge>
      </h4>
      <ul className="divide-y divide-border-hairline rounded-ds-md border border-border-hairline">
        {links.map((item) => (
          <li
            key={item.token}
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3 text-small"
          >
            <div className="grid min-w-0 gap-0.5">
              {item.link.title && (
                <span className="font-medium wrap-anywhere text-text-primary">
                  {item.link.title}
                </span>
              )}
              <span className="text-caption text-text-secondary">
                {[item.link.sourceName, item.link.publishedAt?.slice(0, 10)]
                  .filter(Boolean)
                  .join(" · ") || "Vendor portal link"}
              </span>
            </div>
            <NewsPackVendorLink resolved={item} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** What was supplied: the files modules used, and apart from them those supplied and not used. */
export function EvidenceSources({
  sourceGroups,
  module,
  entries,
  snapshot,
  folder,
  pathway,
  rowTarget,
  newsPack,
}: {
  sourceGroups: SourceGroup[];
  module?: string;
  /** Not read here since Used by became the count alone; Evidence.tsx (not in this task) still passes it. */
  modules?: string[];
  entries: OutputEntry[];
  snapshot: Snapshot;
  folder: string;
  pathway?: string | null;
  /** The place of the file a search result or a link asked for; its row is marked and focused. */
  rowTarget?: number;
  newsPack?: NewsPackEvidence | null;
}) {
  const selected = entries.filter(
    (entry) => entry.selected && (!module || entry.output.module === module),
  );
  const cited = citationsByFile(
    snapshot,
    selected,
    new Set(sourceGroups.flatMap(({ rows }) => rows.map(({ name }) => name))),
  );
  // A row stays when its module read it or when a citation in scope names it.
  const shown = sourceGroups
    .map((group) => ({
      ...group,
      rows: group.rows.filter(
        (source) =>
          !module || source.readBy.includes(module) || citationsOf(cited, source).length > 0,
      ),
    }))
    // With no module chosen an empty group stays and says it is empty: "supplied, not used" has an
    // answer either way. Under a module filter only the groups that hold its files are drawn.
    .filter(({ rows }) => !module || rows.length > 0);
  const places = new Map(
    sourceGroups.flatMap(({ rows }) => rows).map((source, index) => [source, index] as const),
  );
  const slots = typeSlots(sourceGroups);
  const shownRows = shown.flatMap(({ rows }) => rows);
  const largest = Math.max(0, ...shownRows.map(({ readBy }) => readBy.length));
  const typeWords = [...new Set(shownRows.flatMap(({ type }) => (type ? [type] : [])))];
  const legend: LegendEntry[] = [
    ...typeWords.map((word) => ({
      kind: "dot" as const,
      tone: TYPE_TONE[slots.get(word) ?? 8],
      text: word,
    })),
    ...(largest > 0 ? [USED_LEGEND] : []),
  ];
  const vendorLinks = newsPack ? validNewsPackLinks(newsPack, citedNewsPackTokens(selected)) : [];
  const none = shown.every(({ rows }) => rows.length === 0) && vendorLinks.length === 0;
  return (
    <Tile
      span={12}
      label="Sources"
      title="Sources"
      kicker="The supplied files, and which modules read them."
      className="cs-mod-card"
    >
      <UnmatchedCitations cited={cited} folder={folder} pathway={pathway} />
      {none ? (
        <EmptyState className="py-5">
          <EmptyState.Header>
            <EmptyState.FeaturedIcon icon={FileSearch02} />
          </EmptyState.Header>
          <EmptyState.Content>
            <EmptyState.Title as="h3">No source files recorded</EmptyState.Title>
            <EmptyState.Description>
              {module
                ? `No issuer files are listed for ${moduleName(module, pathway)}.`
                : "No issuer files listed in this run’s published record."}
            </EmptyState.Description>
          </EmptyState.Content>
        </EmptyState>
      ) : (
        <>
          <Legend items={legend} />
          {shown.map((group) => (
            <SourceTable
              key={group.label}
              group={group}
              cited={cited}
              scope={module}
              pathway={pathway}
              places={places}
              rowTarget={rowTarget}
              slots={slots}
              largest={largest}
            />
          ))}
          {vendorLinks.length > 0 && <VendorNewsSources links={vendorLinks} />}
        </>
      )}
    </Tile>
  );
}
