import { Button } from "@/components/base/buttons/button";
import { ArrowRight } from "@untitledui/icons";
import { Segmented } from "@/components/kit/Segmented";
import { citedSourcePages, sourceCitationNote } from "../sourceFiles";
import { lazy, Suspense, useEffect, useReducer, useRef, useState, type ReactNode } from "react";
import { moduleName, type Mode } from "../api";
import { card, field, heading } from "../layout";
import {
  comparisonRows,
  evidencePath,
  evidenceToken,
  FORECAST_INPUTS,
  publishedNewsPack,
  readerText,
  resolveEvidenceLocation,
  sectionContainsLine,
  type comparisonForRun,
  type NewsPackEvidence,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Snapshot,
  type Table,
} from "../publishedReport";
import { TraceNewsPack } from "@/pages/library/parts/TraceCitations";
import { handoffBlockAt, HandoffDownload, PublishedTable, traceDetails } from "../ReportContent";
import { NewsPackText } from "./newsPackLinks";
import { ArtifactDownloads } from "./ArtifactDownloads";
import { ReportRecord } from "./Record";
import { namedTable, type ReportView } from "../reportView";
import { plainText, richParts } from "../richText";
import { forecastHandoff, RecordedModelQualifications, type ForecastModel } from "./ForecastRecord";
import { ScriptChecks } from "./ScriptChecks";
import { BARE_MODULE_CODE, handoffName } from "./evidenceLabels";
import { EvidenceGaps, untitledGapRows } from "./EvidenceGaps";
import { EvidenceTrust } from "./EvidenceTrust";
import { EvidenceHandoffs } from "./EvidenceHandoffs";
import { drawnSections, lineIsHidden } from "./evidenceDrawn";
import { Disclosure } from "./evidenceKit";
import { RunCharts } from "./RunCharts";
import { EvidenceSources, sourceRowId, type SourceGroup } from "./EvidenceSources";
import { Bento, Tile } from "./overview/Tile";
import { TraceSplit } from "./TraceSplit";
import { searchEvidence } from "./evidenceSearchModel";
import { EvidenceSearchField, EvidenceSearchResults, EvidenceSearchStatus } from "./EvidenceSearch";

export { hasRecordedGap } from "./EvidenceGaps";

const LazyComparisonTable = lazy(() =>
  import("./Changes").then((file) => ({ default: file.ComparisonTable })),
);

const LazyEvidenceAuditDetails = lazy(() =>
  import("./EvidenceAudit").then((file) => ({ default: file.EvidenceAuditDetails })),
);

function AuditMounted({ onMount }: { onMount: () => void }) {
  useEffect(() => {
    onMount();
  }, [onMount]);
  return null;
}

function AuditDetailsFallback({
  open,
  initiallyOpen,
  onToggle,
  children,
}: {
  open: boolean;
  initiallyOpen: boolean;
  onToggle: (next: boolean) => void;
  children: ReactNode;
}) {
  return (
    <details
      open={open}
      onToggle={(event) => {
        onToggle(event.currentTarget.open);
      }}
      className="min-w-0 lg:col-span-12"
    >
      <summary className="cursor-pointer rounded-ds-lg border border-border-subtle bg-surface-card px-5 py-3 text-h4 font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
        Audit records
      </summary>
      {open && (
        <div className="mt-4 grid min-w-0 gap-4">
          {initiallyOpen && children}
          <p className="text-small text-text-secondary" role="status">
            {initiallyOpen ? "Loading unused handoff sections..." : "Loading audit records..."}
          </p>
        </div>
      )}
    </details>
  );
}

function AuditSection({
  initiallyOpen,
  onReady,
  run,
  snapshot,
  view,
  entries,
  module,
  children,
}: {
  initiallyOpen: boolean;
  onReady: () => void;
  run: PublishedRun;
  snapshot: Snapshot;
  view?: ReportView;
  entries: OutputEntry[];
  module?: string;
  children: ReactNode;
}) {
  const [fallbackOpen, setFallbackOpen] = useState(initiallyOpen);
  return (
    <Suspense
      fallback={
        <AuditDetailsFallback
          open={fallbackOpen}
          initiallyOpen={initiallyOpen}
          onToggle={setFallbackOpen}
        >
          {children}
        </AuditDetailsFallback>
      }
    >
      <AuditMounted onMount={onReady} />
      <LazyEvidenceAuditDetails
        initiallyOpen={fallbackOpen}
        run={run}
        snapshot={snapshot}
        view={view}
        entries={entries}
        module={module}
      >
        {children}
      </LazyEvidenceAuditDetails>
    </Suspense>
  );
}

function ComparisonMeasures({ change }: { change: ReturnType<typeof comparisonForRun> }) {
  if (!change?.pack || change.problem) return null;
  const rows = comparisonRows(change);
  if (!rows.length) return null;
  return (
    <section className={card}>
      <h3 className={heading}>Comparison measures</h3>
      <Suspense fallback={null}>
        <LazyComparisonTable rows={rows} />
      </Suspense>
    </section>
  );
}

/** The line of a handoff's own title: the first level-1 section headed by nothing but a module code. */
function titleLine(sections: Section[]) {
  return sections.find(({ level, heading }) => level === 1 && BARE_MODULE_CODE.test(heading.trim()))
    ?.line;
}

const LIST_MARKER = /^([ \t]*)- +/;
// \x60 is a backtick: a literal one would mislead the class scanner of the static gate.
const FENCE_LINE = /^[ \t]*\x60{3}[^\n]*$/;
const NAMED_HASH = /^(\S.*?) ([a-f0-9]{64})$/;

/** A handoff line as written, without its Markdown: list markers (indentation kept) and code fences. */
function withoutMarkdown(text: string) {
  return text
    .split("\n")
    .filter((item) => !FENCE_LINE.test(item))
    .map((item) => item.replace(LIST_MARKER, "$1"))
    .join("\n");
}

/** One text block of a handoff: a "name hash" source line as a name with its hash in mono. */
function HandoffText({
  text,
  pathway,
  newsPack,
}: {
  text: string;
  pathway?: string | null;
  newsPack?: NewsPackEvidence | null;
}) {
  const plain = withoutMarkdown(text);
  const named = LIST_MARKER.test(text) ? NAMED_HASH.exec(plain) : null;
  if (named)
    return (
      <div className="grid gap-0.5 text-small">
        <p className="font-medium wrap-anywhere text-text-primary">{named[1]}</p>
        <code className="wrap-anywhere text-text-tertiary">{named[2]}</code>
      </div>
    );
  const renderPart = newsPack
    ? (part: string) => <NewsPackText text={part} newsPack={newsPack} />
    : undefined;
  return (
    <p className="whitespace-pre-wrap wrap-anywhere text-text-secondary">
      {richParts(readerText(plain, pathway), undefined, renderPart)}
    </p>
  );
}

function rowView(table: Table, line: number | undefined) {
  const row = table.rows.find((item) => item.line === line);
  return row ? { ...table, rows: [row] } : table;
}

function EvidenceLocation({
  snapshot,
  entry,
  line,
  pathway,
  newsPack,
}: {
  snapshot: Snapshot;
  entry: OutputEntry;
  line?: number;
  pathway?: string | null;
  newsPack?: NewsPackEvidence | null;
}) {
  if (entry.output.parseError)
    return (
      <p className="text-text-secondary">This module's output could not be read into sections.</p>
    );
  const title = titleLine(entry.sections);
  const sections = drawnSections(entry)
    // CP-2G's forecast inputs are the model's raw JSON: drawn only when the address targets them.
    .filter(
      (section) =>
        line !== undefined ||
        entry.output.module !== "CP-2G" ||
        section.heading !== FORECAST_INPUTS,
    )
    // The title of a handoff is the module's code: with nothing under it, it heads nothing in the
    // whole view and the card names the module. A location that points at it still draws it.
    .filter((section) => section.line !== title || section.blocks.length > 0 || line !== undefined);
  const visible =
    line === undefined
      ? sections
      : sections.filter((section) => sectionContainsLine(section, line));
  return visible.length ? (
    visible.map((section) => (
      <section key={section.line} className="grid gap-3 border-t border-border-hairline pt-3">
        <h3 className="font-semibold text-text-primary">
          {section.line === title
            ? moduleName(entry.output.module, pathway)
            : richParts(readerText(section.heading, pathway))}
        </h3>
        {section.blocks.map((block, index) => {
          if (block.type === "equity")
            return block.text ? (
              <pre key={`equity-${String(block.line)}`} className="whitespace-pre-wrap">
                {block.text}
              </pre>
            ) : null;
          if (
            line !== undefined &&
            section.line !== line &&
            block.line !== line &&
            !(block.type === "table" && block.rows.some((row) => row.line === line))
          )
            return null;
          const { basis, chips } = traceDetails(
            snapshot,
            entry,
            section,
            block,
            line ?? block.line,
          );
          const rowCitations =
            block.type === "table"
              ? [
                  { line: block.line, cells: ["Table"] },
                  ...block.rows.filter(
                    (row) =>
                      line === undefined ||
                      line === section.line ||
                      line === block.line ||
                      row.line === line,
                  ),
                ]
                  .map((row) => ({
                    line: row.line,
                    label:
                      readerText(row.cells[0] ?? "", pathway) || `Handoff line ${String(row.line)}`,
                    chips: (snapshot.chips[`${entry.output.id}:${String(row.line)}`] ?? []).filter(
                      (chip) =>
                        block.headers.some((header) =>
                          /source|basis|reference|citation/i.test(header),
                        ) ||
                        chip.file ||
                        chip.source ||
                        chip.quote ||
                        chip.excerpt ||
                        !/cites no page|no page or register/i.test(chip.reason ?? chip.label ?? ""),
                    ),
                  }))
                  .filter((row) => row.chips.length > 0)
              : [];
          return (
            <div
              className="grid gap-2"
              key={`${block.type}-${String(block.line)}`}
              // Only the first block at a line is the anchor: a fault shares its paragraph's line.
              id={
                section.blocks.findIndex((item) => item.line === block.line) === index
                  ? `evidence-${evidenceToken(entry, block.line)}`
                  : undefined
              }
            >
              {block.type === "table" ? (
                <PublishedTable
                  table={rowView(block, line)}
                  heading={plainText(section.heading)}
                  evidence
                  newsPack={newsPack}
                  pathway={pathway}
                />
              ) : block.type === "tableError" ? (
                <div
                  role="note"
                  aria-label={`Table parse diagnostic at line ${String(block.line)}`}
                  className="grid min-w-0 gap-2 rounded-ds-sm border border-warning-edge bg-warning-fill p-3 text-small"
                >
                  <p className="font-medium text-warning-text">
                    Line {block.line}: {readerText(block.message, pathway)}
                  </p>
                  {block.raw && (
                    <pre className="max-h-60 overflow-auto rounded-ds-xs bg-surface-subtle p-2 text-caption whitespace-pre-wrap wrap-anywhere text-text-secondary">
                      {block.raw}
                    </pre>
                  )}
                </div>
              ) : section.heading === FORECAST_INPUTS ? (
                <pre className="max-h-100 overflow-auto rounded-ds-sm bg-surface-subtle p-3 text-caption whitespace-pre-wrap wrap-anywhere">
                  {withoutMarkdown(block.text).trim()}
                </pre>
              ) : (
                <HandoffText text={block.text} pathway={pathway} newsPack={newsPack} />
              )}
              {block.type === "table" && basis && (
                <p className="text-small text-text-secondary">
                  <NewsPackText text={readerText(basis, pathway)} newsPack={newsPack} />
                </p>
              )}
              {block.type === "table" && rowCitations.length > 0 && (
                <ul className="grid gap-3">
                  {rowCitations.map((row) => (
                    <li key={row.line}>
                      <h4 className="font-medium text-text-primary">
                        {richParts(row.label, (text) => readerText(text, pathway))}
                      </h4>
                      <ul className="grid gap-2">
                        {row.chips.map((chip, chipIndex) => (
                          <EvidenceCitation
                            key={chipIndex}
                            chip={chip}
                            outputId={entry.output.id}
                            pathway={pathway}
                            newsPack={newsPack}
                          />
                        ))}
                      </ul>
                    </li>
                  ))}
                </ul>
              )}
              {block.type !== "table" && block.type !== "tableError" && chips.length > 0 && (
                <ul className="grid gap-2">
                  {chips.map((chip, chipIndex) => (
                    <EvidenceCitation
                      key={chipIndex}
                      chip={chip}
                      outputId={entry.output.id}
                      pathway={pathway}
                      newsPack={newsPack}
                    />
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </section>
    ))
  ) : (
    <p className="text-text-secondary">This location is unavailable in the published handoff.</p>
  );
}

function EvidenceCitation({
  chip,
  outputId,
  pathway,
  newsPack,
}: {
  chip: Snapshot["chips"][string][number];
  outputId: string;
  pathway?: string | null;
  newsPack?: NewsPackEvidence | null;
}) {
  const note = sourceCitationNote(chip);
  const pages = citedSourcePages(outputId.split("/")[0] ?? "", chip);
  const sourceRef = chip.file ?? chip.source;
  return (
    <li className="border-t border-border-hairline py-3 text-small text-text-secondary">
      <p className="font-medium wrap-anywhere text-text-primary">
        {chip.label && <NewsPackText text={readerText(chip.label, pathway)} newsPack={newsPack} />}
      </p>
      {sourceRef && (
        <p className="wrap-anywhere">
          <NewsPackText text={sourceRef} newsPack={newsPack} />
        </p>
      )}
      {note && (
        <p>
          <NewsPackText text={note} newsPack={newsPack} />
        </p>
      )}
      {chip.excerpt && (
        <blockquote
          role="region"
          aria-label={`Passage from ${chip.label ? readerText(chip.label, pathway) : "the cited source"}`}
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="mt-1 max-h-60 overflow-y-auto border-l-2 border-border-hairline pl-3 wrap-anywhere"
        >
          {chip.excerpt}
        </blockquote>
      )}
      {pages && (
        <>
          <p>{pages}</p>
          <p className="text-caption text-text-tertiary">
            Pages follow the source supplied to this run and may differ from the filing’s printed
            pages.
          </p>
        </>
      )}
      {chip.sha256 && <code className="mt-1 block wrap-anywhere">{chip.sha256}</code>}
    </li>
  );
}

const tabs = [
  { key: "trust", label: "Trust" },
  { key: "find", label: "Find a figure" },
  { key: "missing", label: "What's missing" },
  { key: "audit", label: "Audit" },
] as const;
type EvidenceTab = (typeof tabs)[number]["key"];

const LEGACY_TAB = new Map<string, EvidenceTab>([
  ["summary", "trust"],
  ["trace", "find"],
  ["sources", "trust"],
  ["gaps", "missing"],
  ["checks", "audit"],
  ["record", "audit"],
]);
const RECORD_TARGETS = ["notes", "run", "comparison", "files"] as const;
type RecordTarget = (typeof RECORD_TARGETS)[number];
const asRecordTarget = (word: string | undefined) => RECORD_TARGETS.find((item) => item === word);

function evidenceRoute(entries: OutputEntry[], target: string | undefined) {
  const [section = "", second, third] = (target ?? "").split("/");
  const explicitRecord = section === "record";
  const recordTarget = explicitRecord
    ? (asRecordTarget(second) ?? asRecordTarget(third))
    : undefined;
  const module = (explicitRecord && asRecordTarget(second)) || second === "-" ? undefined : second;
  const sourceDetails = section === "sources";
  const file = sourceDetails ? /^file-(\d+)$/.exec(third ?? "")?.[1] : undefined;
  const location = section ? resolveEvidenceLocation(entries, section) : null;
  const namedTab = tabs.find(({ key }) => key === section)?.key ?? LEGACY_TAB.get(section);
  const invalidTraceAddress = Boolean(section && !namedTab && !location);
  const tab = namedTab ?? (section ? "find" : "trust");
  return {
    module,
    location,
    invalidTraceAddress,
    tab,
    recordTarget,
    sourceDetails,
    sourceRow: file === undefined ? undefined : Number(file),
    explicitAudit: explicitRecord || section === "checks",
    checksOnly: section === "checks",
    traceIndex: section === "trace",
  };
}

function EvidenceNavigation({
  modules,
  tab,
  selectedModule,
  pathway,
}: {
  modules: string[];
  tab: EvidenceTab;
  selectedModule?: string;
  pathway?: string | null;
}) {
  const href = (key: EvidenceTab, module?: string) =>
    `#evidence/${key}${module ? `/${module}` : ""}`;
  return (
    <>
      <h2 className="font-display text-h2">Evidence</h2>
      <div className="cs-mod-tabs flex flex-wrap items-end justify-between gap-3">
        <Segmented
          label="Evidence sections"
          current={tab}
          segments={tabs.map((item) => ({ ...item, href: href(item.key, selectedModule) }))}
        />
        {(tab !== "find" || selectedModule) && (
          <label className="grid gap-1 text-small">
            Module
            <select
              className={`${field} min-h-8 max-[480px]:min-h-11`}
              value={selectedModule ?? ""}
              onChange={(event) => {
                window.location.assign(href(tab, event.target.value));
              }}
            >
              <option value="">All modules</option>
              {modules.map((id) => (
                <option value={id} key={id}>
                  {moduleName(id, pathway)}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
    </>
  );
}

function EvidenceHandoff({
  run,
  entry,
  line,
  snapshot,
}: {
  snapshot: Snapshot;
  run: PublishedRun;
  entry: OutputEntry;
  line?: number;
}) {
  return (
    <Tile
      span={12}
      label={`${moduleName(entry.output.module, run.pathway)} handoff`}
      title={`${moduleName(entry.output.module, run.pathway)} · ${
        line === undefined ? "Handoff evidence" : `Line ${String(line)}`
      }`}
      kicker={line === undefined ? undefined : "Where the line sits in its handoff."}
      className="cs-mod-card"
      trace={<HandoffDownload run={run} entry={entry} />}
    >
      <EvidenceLocation
        snapshot={snapshot}
        entry={entry}
        line={line}
        pathway={run.pathway}
        newsPack={entry.output.module === "CP-NEWS" ? publishedNewsPack(run) : null}
      />
    </Tile>
  );
}

/**
 * Brings an address's target into view and puts focus on it, once the target is drawn: the page
 * may draw it after the address arrives. A new address lands again; the same one does not.
 */
function useLandOn(address: string | undefined, id: string | undefined) {
  const landed = useRef<string | undefined>(undefined);
  const landedNode = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!address || !id) {
      landed.current = undefined;
      landedNode.current = null;
      return;
    }
    const target = document.getElementById(id);
    if (
      landed.current === address &&
      landedNode.current !== null &&
      landedNode.current.isConnected &&
      landedNode.current === target
    ) {
      return;
    }
    // After the frame's own "a new address opens at the top" reset, which runs in the same commit.
    const timer = window.setTimeout(() => {
      const element = document.getElementById(id);
      if (!element) return;
      landed.current = address;
      landedNode.current = element;
      element.scrollIntoView({ block: "start" });
      element.focus({ preventScroll: true });
    }, 0);
    return () => {
      window.clearTimeout(timer);
    };
  });
}

const CLAIM_ID = "evidence-claim";

/** Where a saved Evidence address lands when its original section is drawn. */
function landingId({
  recordTarget,
  sourceRow,
  location,
  claim,
}: Pick<ReturnType<typeof evidenceRoute>, "recordTarget" | "sourceRow" | "location"> & {
  claim: boolean;
}) {
  if (recordTarget)
    return `evidence-record-${recordTarget === "comparison" ? "run" : recordTarget}`;
  if (sourceRow !== undefined) return sourceRowId(sourceRow);
  if (!location) return undefined;
  return claim ? CLAIM_ID : "evidence-trace";
}

/**
 * The run's handoffs as a short list of links, each opening that handoff line by line. The hashes
 * and the files are machinery of the Record tab, and stay there.
 */
function HandoffIndex({
  entries,
  module,
  run,
}: {
  entries: OutputEntry[];
  module?: string;
  run: PublishedRun;
}) {
  const shown = entries.filter((item) => !module || item.output.module === module);
  return (
    <Tile
      span={12}
      label="Handoffs"
      title="Handoffs"
      className="cs-mod-card"
      kicker={
        <>
          Open a handoff to read it line by line.{" "}
          <a
            href={`#evidence/record${module ? `/${module}` : ""}/files`}
            className="rounded-ds-xs text-text-link underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            Hashes and downloads are in Audit
          </a>
          .
        </>
      }
    >
      {shown.length === 0 ? (
        <p className="text-small text-text-secondary">
          No handoff files were delivered for this run.
        </p>
      ) : (
        <ul className="grid min-w-0 gap-x-6 sm:grid-cols-2 xl:grid-cols-3">
          {shown.map((item) => (
            <li key={item.output.id} className="min-w-0 border-t border-border-hairline">
              <Button
                href={evidencePath(run.folder, item)}
                color="link-gray"
                size="sm"
                className="min-h-8 underline max-[480px]:min-h-11"
                iconTrailing={ArrowRight}
              >
                {handoffName(item, run.pathway)}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Tile>
  );
}

function assumptionSourceLines(
  handoff: OutputEntry | undefined,
  register: NonNullable<ForecastModel["register"]>,
) {
  const lines = new Map<string, number | null>();
  const table = handoff && namedTable(handoff, register.heading, register.headers);
  if (
    !table ||
    table.headers.length !== register.headers.length ||
    !table.headers.every((header, index) => header === register.headers[index])
  )
    return lines;
  for (const row of table.rows) {
    if (row.cells.length !== register.headers.length) continue;
    const key = JSON.stringify(row.cells);
    lines.set(key, lines.has(key) ? null : row.line);
  }
  return lines;
}

function AssumptionRegister({
  model,
  entries,
  folder,
  pathway,
}: {
  model: ForecastModel;
  entries: OutputEntry[];
  folder: string;
  pathway?: string | null;
}) {
  const register = model.register;
  if (!register) {
    if (!model.registerFault) return null;
    return (
      <section
        aria-label={`Assumption register: ${model.id}`}
        className="cs-mod-well grid min-w-0 grid-cols-1 gap-3 rounded-ds-md border border-border-hairline p-4"
      >
        <p className="wrap-anywhere">Model {model.id}</p>
        <div
          role="note"
          aria-label="Assumption register may be missing"
          className="min-w-0 rounded-ds-sm border border-warning-edge bg-warning-fill p-3 text-small"
        >
          <p className="font-medium text-warning-text">{model.registerFault}</p>
        </div>
      </section>
    );
  }
  const handoff = forecastHandoff(model, entries, folder);
  const lines = assumptionSourceLines(handoff, register);
  return (
    <section
      aria-label={`Assumption register: ${model.id}`}
      className="cs-mod-well grid min-w-0 grid-cols-1 gap-3 rounded-ds-md border border-border-hairline p-4"
    >
      <h4 className="text-h4 font-medium text-text-primary">{register.heading}</h4>
      <p className="wrap-anywhere">Model {model.id}</p>
      {register.intro && <p>{register.intro}</p>}
      {register.warning && (
        <div
          role="note"
          aria-label="Assumption register may be incomplete"
          className="min-w-0 rounded-ds-sm border border-warning-edge bg-warning-fill p-3 text-small"
        >
          <p className="font-medium text-warning-text">{register.warning}</p>
        </div>
      )}
      {/* A recorded register can be wider than the viewport. */}
      <div
        role="region"
        aria-label={register.heading}
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        className="cs-mod-table-wrap min-w-0 overflow-x-auto"
      >
        <table className="w-full border-collapse text-small">
          <caption className="sr-only">{register.heading}</caption>
          <thead>
            <tr>
              {register.headers.map((header, index) => (
                <th key={index} scope="col" className="px-3 py-2 text-left">
                  {header}
                </th>
              ))}
              <th scope="col" className="px-3 py-2 text-left">
                Evidence
              </th>
            </tr>
          </thead>
          <tbody>
            {register.rows.map((cells, index) => {
              const line = lines.get(JSON.stringify(cells));
              return (
                <tr key={index} className="border-t border-border-hairline align-top">
                  {cells.map((cell, i) => (
                    <td key={i} className="px-3 py-2">
                      {readerText(cell, pathway)}
                    </td>
                  ))}
                  <td className="px-3 py-2">
                    {handoff && line != null ? (
                      <Button
                        href={evidencePath(folder, handoff, line)}
                        color="link-gray"
                        size="sm"
                        className="min-h-8 max-[480px]:min-h-11"
                      >
                        Source row
                      </Button>
                    ) : (
                      "Source row not matched"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

type EvidenceProps = {
  snapshot: Snapshot;
  run: PublishedRun;
  entries: OutputEntry[];
  target?: string;
  comparison?: ReactNode;
  change?: ReturnType<typeof comparisonForRun>;
  mode: Mode;
  models?: ForecastModel[];
  view?: ReportView;
};

function AuditRecord({
  run,
  entries,
  mode,
  module,
  models,
  recordTarget,
}: EvidenceProps & {
  module?: string;
  recordTarget?: RecordTarget;
}) {
  return (
    <>
      <Disclosure
        id="evidence-record-run"
        title="Show the run record"
        hint="Calls, cap, spend, models and comparison"
        open={
          recordTarget === "run" ||
          recordTarget === "comparison" ||
          Boolean(run.changes?.note || run.changes?.problem)
        }
      >
        <ReportRecord run={run} entries={entries} module={module} mode={mode} />
      </Disclosure>
      <EvidenceHandoffs entries={entries} module={module} run={run} />
      <div id="evidence-record-files" tabIndex={-1} className="min-w-0 outline-none lg:col-span-12">
        {run.evidence.downloads.length > 0 ? (
          <ArtifactDownloads folder={run.folder} />
        ) : (
          <Tile
            span={12}
            label="Model and calculation files"
            title="Model and calculation files"
            className="cs-mod-card"
          >
            <p className="text-small text-text-secondary">
              No model or calculation downloads are listed for this run.
            </p>
          </Tile>
        )}
      </div>
      {(!module || module === "CP-2G") && models && models.length > 0 && (
        <Disclosure
          id="evidence-record-notes"
          title="Show model notes, limitations and assumption registers"
          hint={`${String(models.length)} ${models.length === 1 ? "model" : "models"}, as recorded for the forecast`}
          open={recordTarget === "notes"}
        >
          <RecordedModelQualifications models={models} />
          {models.map((model) => (
            <AssumptionRegister
              key={model.id}
              model={model}
              entries={entries}
              folder={run.folder}
              pathway={run.pathway}
            />
          ))}
        </Disclosure>
      )}
    </>
  );
}

function FindFigure({
  entries,
  run,
  snapshot,
  module,
}: Pick<EvidenceProps, "entries" | "run" | "snapshot"> & { module?: string }) {
  const [query, setQuery] = useState("");
  const found = searchEvidence(
    query,
    module ? entries.filter(({ output }) => output.module === module) : entries,
    run,
    snapshot,
    module,
  );
  return (
    <div className="grid min-w-0 gap-3 lg:col-span-12">
      <EvidenceSearchField value={query} onChange={setQuery} />
      <EvidenceSearchStatus query={query} found={found} />
      {query.trim() && <EvidenceSearchResults found={found} />}
    </div>
  );
}

export function ReportEvidence(props: EvidenceProps) {
  const { snapshot, run, entries, target, comparison, change } = props;
  const { evidence } = run;
  const newsPack = publishedNewsPack(run);
  const checks = evidence.scriptChecks ?? [];
  const route = evidenceRoute(entries, target);
  const { module, tab, location, recordTarget, sourceDetails, sourceRow, traceIndex } = route;
  const entry = location?.entry;
  const line = location?.line;
  const claim = Boolean(
    entry && line !== undefined && !lineIsHidden(entry, line) && handoffBlockAt(entry, line),
  );
  const landing = landingId({ ...route, claim });
  const [, notifyAuditReady] = useReducer((tick: number) => tick + 1, 0);
  useLandOn(landing && target, landing);
  const modules = [
    ...new Set([
      ...entries.map((item) => item.output.module),
      ...checks.map((record) => record.module),
    ]),
  ];
  const sources: SourceGroup[] = [
    { label: "Used by a module", rows: evidence.sources },
    { label: "Supplied, not used", rows: evidence.unused },
    { label: "Not recorded as used", rows: evidence.unrecorded },
  ];

  return (
    <div className="cs-mod-frame grid min-w-0 gap-5">
      <EvidenceNavigation
        modules={modules}
        tab={tab}
        selectedModule={entry?.output.module ?? module}
        pathway={run.pathway}
      />
      <TraceNewsPack.Provider value={entry?.output.module === "CP-NEWS" ? newsPack : null}>
        <Bento>
          {tab === "trust" && !sourceDetails && (
            <EvidenceTrust
              run={run}
              entries={entries}
              sources={sources}
              checks={checks}
              snapshot={snapshot}
              module={module}
            />
          )}
          {sourceDetails && (
            <EvidenceSources
              sourceGroups={sources}
              module={module}
              modules={[...new Set(entries.map((item) => item.output.module))]}
              entries={entries}
              snapshot={snapshot}
              folder={run.folder}
              pathway={run.pathway}
              rowTarget={sourceRow}
              newsPack={newsPack}
            />
          )}
          {tab === "find" && (
            <FindFigure
              key={JSON.stringify([run.folder, target])}
              entries={entries}
              run={run}
              snapshot={snapshot}
              module={module}
            />
          )}
          {entry && (
            <h3 id="evidence-trace" tabIndex={-1} className="sr-only">
              {`Trace: ${moduleName(entry.output.module, run.pathway)}${
                line === undefined ? ", whole handoff" : `, handoff line ${String(line)}`
              }`}
            </h3>
          )}
          {location && line !== undefined && (
            <TraceSplit
              snapshot={snapshot}
              run={run}
              entry={location.entry}
              line={line}
              index={location.index}
              claimId={CLAIM_ID}
            />
          )}
          {entry && <EvidenceHandoff snapshot={snapshot} run={run} entry={entry} line={line} />}
          {route.invalidTraceAddress && (
            <section
              role="alert"
              className="grid min-w-0 gap-2 rounded-ds-lg border border-warning-edge bg-warning-fill p-5 sm:p-6 lg:col-span-12"
            >
              <h3 className="text-h4 font-medium text-warning-text">Evidence link unavailable</h3>
              <p className="text-text-secondary">
                This link does not match a saved handoff in this report. Find a figure to choose
                another location.
              </p>
            </section>
          )}
          {traceIndex && <HandoffIndex entries={entries} module={module} run={run} />}
          {traceIndex && (!module || module === "CP-8") && (comparison || change) && (
            <div className="min-w-0 lg:col-span-12">
              {comparison ?? <ComparisonMeasures change={change ?? null} />}
            </div>
          )}
          {tab === "missing" && (
            <EvidenceGaps
              key={JSON.stringify([run.folder, module])}
              run={run}
              entries={entries}
              module={module}
              snapshot={snapshot}
              view={props.view}
            />
          )}
          {tab === "audit" && (
            <AuditSection
              key={JSON.stringify([run.folder, target])}
              initiallyOpen={route.explicitAudit}
              onReady={notifyAuditReady}
              run={run}
              snapshot={snapshot}
              view={props.view}
              entries={entries}
              module={module}
            >
              <ScriptChecks
                records={checks}
                module={module}
                pathway={run.pathway}
                untitled={untitledGapRows(entries, module)}
                folder={run.folder}
              />
              {!route.checksOnly && (
                <AuditRecord {...props} module={module} recordTarget={recordTarget} />
              )}
            </AuditSection>
          )}
          {tab === "audit" && props.view && !module && (
            <div
              id="evidence-run-charts"
              tabIndex={-1}
              className="cs-mod-card min-w-0 scroll-mt-4 rounded-ds-lg border border-border-subtle bg-surface-card p-5 focus:outline-2 focus:outline-offset-2 focus:outline-focus sm:p-6 lg:col-span-12"
            >
              <RunCharts view={props.view} folder={run.folder} />
            </div>
          )}
        </Bento>
      </TraceNewsPack.Provider>
    </div>
  );
}
