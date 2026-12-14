import { ArrowRight } from "@untitledui/icons";
import { Fragment, useContext, useState, type ContextType, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { MissingValue } from "@/components/gap/MissingValue";
import { StatusBadge } from "@/components/status/StatusBadge";
import { STATUS_SETS } from "@/components/status/sets";
import { StatusShape } from "@/components/status/shapes";
import type { ModuleState } from "@/pages/library/slice";
import { RunContext } from "@/pages/library/parts/RunContext";
import { TRACE_HOST, TraceButton, TraceControl } from "@/pages/library/parts/TraceControl";
import { TraceDrawer } from "@/pages/library/parts/TraceDrawer";
import { localTrace, traceState } from "@/pages/library/parts/TraceParts";
import { cx } from "@/utils/cx";
import { FindingParagraph, PublishedTable, readFinding } from "../ReportContent";
import {
  containsReference,
  eachClauseOnce,
  evidencePath,
  readerText,
  type OutputEntry,
  type Section,
  type Table,
} from "../publishedReport";
import { traceKey } from "../reportView";
import { readGaps, type GapReaderRow } from "./gapReader";
import { gaugeGapRows } from "./overview/creditGaugeData";
import { GapNote, Tile } from "./overview/Tile";
import { stageOf } from "./stageNumber";
import {
  CONTRARY,
  KEY_FINDINGS,
  readable,
  type Basis,
  type BottomLineSource,
  type TextBlock,
  type WrittenLimitations,
} from "./moduleFrameModel";
import { unitCells } from "../moneyUnits";
import { holdsCode, proseWithoutMachinery, readableTitle } from "./moduleRecordsModel";
import type { ModuleNarrative } from "./narrativeModel";

const MISSING_PASSAGE = "Not established for this run. The module wrote no such passage.";

const NO_TEXT = "This passage holds no text.";
const NO_ROWS = "This table has no rows.";

export type FrameModule = { id: string; name: string; state: ModuleState };

/** The page's section anchors, for the navigator's "On this page" entries. */
export const ANCHOR = {
  bottomLine: "module-bottom-line",
  figures: "module-figures",
  findings: "module-key-findings",
  contrary: "module-contrary",
  commentary: "module-commentary",
  limitations: "module-limitations",
  records: "module-records",
  slot: (id: string) => `module-slot-${id}`,
  section: (line: number) => `module-section-${String(line)}`,
} as const;

/** A heading's text that the navigator can move focus to. */
export function Anchor({ id, children }: { id: string; children: ReactNode }) {
  return (
    <span
      id={id}
      tabIndex={-1}
      className="scroll-mt-4 rounded-ds-xs outline-focus-ring focus-visible:outline-2"
    >
      {children}
    </span>
  );
}

/**
 * The trace control for a key the page may not hold: a line the handoff does not contain has no
 * trace, and draws the missing-trace marker instead of failing the page.
 */
export function HeldTrace({ trace, label }: { trace: string; label: string }) {
  const run = useContext(RunContext);
  const held = run !== null && Object.hasOwn(run.traces, trace);
  return <TraceControl trace={held ? trace : null} label={label} />;
}

function SlashCircle() {
  return (
    <span className="flex flex-none text-warning-mark">
      <StatusShape shape={STATUS_SETS["Module state"]["Not assessable"].shape} />
    </span>
  );
}

function heldTraceKey(run: ContextType<typeof RunContext>, entry: OutputEntry, line: number) {
  const trace = traceKey(entry, line);
  return run !== null && Object.hasOwn(run.traces, trace) ? trace : null;
}

/**
 * A section's paragraphs as a numbered list in written order (O-20, ruling 22), rendered openly
 * through `FindingParagraph` (`ShapedNarrative`, 3-line visual clamp guardrail) with one trace
 * control per item and no "Read more" or "Show N more" collapses.
 */
export function LeadFindings({
  blocks,
  entry,
  folder,
  pathway,
  heading,
}: {
  blocks: readonly TextBlock[];
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  heading: string;
}) {
  const run = useContext(RunContext);
  if (!blocks.length) return null;
  return (
    <div className="grid min-w-0 gap-3">
      <ol
        className="m-0 flex list-none flex-col divide-y divide-border-hairline p-0"
        aria-label={`${heading}, leads`}
      >
        {blocks.map((block, at) => (
          <li key={block.line} className="flex min-w-0 items-start gap-3 py-3 first:pt-0 last:pb-0">
            <span className="font-mono text-small font-medium text-text-link tabular-nums">
              {String(at + 1)}.
            </span>
            <div className="min-w-0 flex-1">
              <FindingParagraph
                block={block}
                trace={heldTraceKey(run, entry, block.line)}
                href={evidencePath(folder, entry, block.line)}
                pathway={pathway}
                clamp={3}
              />
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function BottomLineText({
  source,
  entry,
  folder,
  pathway,
}: {
  source: NonNullable<BottomLineSource>;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const line = source.kind === "passage" ? source.block.line : source.line;
  const original =
    source.kind === "passage"
      ? source.block
      : { type: "text" as const, line, end: line, text: source.text };
  const run = useContext(RunContext);
  return (
    <div
      id={ANCHOR.bottomLine}
      tabIndex={-1}
      className="cs-mod-bottom-line grid min-w-0 gap-2 scroll-mt-4 rounded-ds-xs outline-focus-ring focus-visible:outline-2"
    >
      <FindingParagraph
        block={original}
        trace={heldTraceKey(run, entry, line)}
        href={evidencePath(folder, entry, line)}
        pathway={pathway}
        clamp={false}
        traceLabel="Show sources for the bottom line"
      />
    </div>
  );
}

/** The bottom line's further paragraphs: always rendered openly in a clean stack. */
function Continuation({
  source,
  entry,
  folder,
  pathway,
}: {
  source: NonNullable<BottomLineSource>;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const run = useContext(RunContext);
  if (source.kind !== "passage" || !source.rest.length) return null;
  return (
    <div className="order-4 flex min-w-0 flex-col gap-3 lg:col-span-2 lg:row-start-3">
      {source.rest.map((block) => (
        <FindingParagraph
          key={block.line}
          block={block}
          trace={heldTraceKey(run, entry, block.line)}
          href={evidencePath(folder, entry, block.line)}
          pathway={pathway}
          clamp={3}
        />
      ))}
    </div>
  );
}

/** The text closed by one full stop, so the link after it starts a new sentence. */
const closedSentence = (text: string) => `${text.trim().replace(/[.\s]+$/, "")}.`;

function stageLine(module: FrameModule) {
  const stage = stageOf(module.id);
  return stage.number ? `${stage.name} · stage ${String(stage.number)} of ${String(stage.of)}` : "";
}

/** The basis of the figures, as the handoff states it: the entity named, a gap cell drawn as one. */
function BasisLine({
  basis,
  entry,
  folder,
}: {
  basis: NonNullable<Basis>;
  entry: OutputEntry;
  folder: string;
}) {
  if (basis.kind === "periods")
    return <p className="text-small text-text-small-strong">Periods {basis.periods.join(", ")}</p>;
  return (
    <p className="text-small text-text-small-strong">
      {basis.entity && <span className="font-medium text-text-primary">{basis.entity}: </span>}
      {basis.parts.map((part, at) => (
        <Fragment key={part.name}>
          {at > 0 && " · "}
          {part.gap ? (
            <span className="rounded-ds-xs border border-dashed border-border-gap px-1 text-gap-text">
              {part.name}: {part.text}
            </span>
          ) : part.name === "Fiscal year end" ? (
            `Fiscal year end ${part.text}`
          ) : (
            part.text
          )}
        </Fragment>
      ))}
      {basis.entities > 1 && (
        <span className="text-text-tertiary">
          {` · ${String(basis.entities)} reporting entities; first shown. `}
          <Button href={evidencePath(folder, entry, basis.line)} color="link-gray" size="sm">
            Entity period key in Evidence
          </Button>
        </span>
      )}
    </p>
  );
}

/** Below the title, across the tile, under a hairline. */
function Bottom({ children }: { children: ReactNode }) {
  return (
    <div className="order-2 min-w-0 border-t border-border-hairline pt-5 lg:col-span-2 lg:row-start-2">
      {children}
    </div>
  );
}

/** What the header draws under its hairline: the bottom line, else what is true of it. */
function HeaderBottom({
  entry,
  bottomLine,
  hollow,
  owed,
  fixed,
  folder,
  pathway,
}: {
  entry?: OutputEntry;
  bottomLine: BottomLineSource;
  hollow?: Section;
  owed: boolean;
  fixed: boolean;
  folder: string;
  pathway?: string | null;
}) {
  if (entry?.output.parseError) {
    const reason = entry.output.parseError;
    return (
      <Bottom>
        {fixed && <Anchor id={ANCHOR.bottomLine}>Bottom line</Anchor>}
        <GapNote>
          This module's output could not be read into sections
          {containsReference(reason)
            ? "."
            : `: ${closedSentence(readerText(reason, pathway))}`}{" "}
          <Button href={evidencePath(folder, entry)} color="link-gray" size="sm">
            Open Evidence
          </Button>
        </GapNote>
      </Bottom>
    );
  }
  if (entry && bottomLine)
    return (
      <Bottom>
        <BottomLineText source={bottomLine} entry={entry} folder={folder} pathway={pathway} />
      </Bottom>
    );
  if (entry && hollow)
    return (
      <Bottom>
        <span className="text-caption text-text-small-strong">
          <Anchor id={ANCHOR.bottomLine}>Bottom line</Anchor>
        </span>
        <HollowPassage
          section={hollow}
          title="Bottom line"
          entry={entry}
          folder={folder}
          pathway={pathway}
        />
      </Bottom>
    );
  if (fixed)
    return (
      <Bottom>
        <div className="grid gap-2 text-caption text-text-small-strong">
          <Anchor id={ANCHOR.bottomLine}>Bottom line</Anchor>
          <MissingValue subject="Bottom line" reason="not in this run" />
        </div>
      </Bottom>
    );
  return owed ? (
    <Bottom>
      <GapNote>{MISSING_PASSAGE}</GapNote>
    </Bottom>
  ) : null;
}

/**
 * The reader's rows for one module, from the entry alone (its undrawn gauge figures included; a caller that
 * holds the slots passes its own rows to `ModuleHeader`). The entry's own Limitations passage is
 * read, whether or not it is the handoff the report uses.
 */
function headerGapRows(entry: OutputEntry, moduleId: string, pathway?: string | null) {
  return readGaps([entry], {
    module: moduleId,
    ownLimitations: { pathway },
    unfilled: gaugeGapRows(entry),
  });
}

function TitleRow({ module, source }: { module: FrameModule; source?: ReactNode }) {
  const blocked = module.state === "Not assessable";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <h2 className="min-w-0 font-display text-h4 text-balance wrap-anywhere sm:text-h3">
        {module.name}
      </h2>
      {blocked ? (
        <span className="flex items-center gap-1.5 text-small font-medium text-warning-text">
          <SlashCircle />
          Not assessable
        </span>
      ) : (
        <StatusBadge
          set="Module state"
          state={module.state}
          className={
            module.state === "Delivered"
              ? "border-action-subtle-hover bg-pastel-blue-fill text-pastel-blue-ink [&_svg]:text-pastel-blue-ink"
              : undefined
          }
        />
      )}
      {source}
    </div>
  );
}

type SourceRow = GapReaderRow & { entry?: OutputEntry | null; line?: number | null };

/** The Basis line written in a limitation's own paragraph (found by the reader row's handoff line). */
function limitationBasis({ entry, line }: SourceRow): string[] {
  if (!entry || line == null) return [];
  const block = entry.sections
    .flatMap((section) => section.blocks)
    .find(
      (candidate): candidate is TextBlock => candidate.type === "text" && candidate.line === line,
    );
  const text =
    block?.text ?? (entry.output.summary?.line === line ? entry.output.summary.limitation : "");
  const basis = text ? readFinding(text).basis?.trim() : undefined;
  return basis ? [basis] : [];
}

/**
 * The module's source icon (§1.9.4): the state and count come from the gap reader's rows for this
 * module, gaps (register gaps and unfilled slots) before limitations; the pane lists their reasons.
 * With no row to open it draws nothing.
 */
function ModuleSourceIcon({ rows, moduleId }: { rows: readonly SourceRow[]; moduleId: string }) {
  const [open, setOpen] = useState(false);
  const gaps = rows.filter(({ kind }) => kind !== "limitation").map(({ reason }) => reason);
  const limitations = rows.filter(({ kind }) => kind === "limitation").map(({ reason }) => reason);
  if (!gaps.length && !limitations.length) return null;
  const basis = [
    ...new Set(rows.flatMap((row) => (row.kind === "limitation" ? limitationBasis(row) : []))),
  ];
  const trace = localTrace("this module", { gaps, limitations, basis });
  return (
    <div className={gaps.length === 1 ? "cs-module-single-gap" : undefined}>
      <TraceButton
        label={trace.title}
        status={traceState(trace)}
        open={() => {
          setOpen(true);
        }}
      />
      {open && (
        <TraceDrawer
          trace={trace}
          evidenceHref={`#evidence/missing/${moduleId}`}
          isOpen
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}

/**
 * The module's header tile (P1): name, state and basis, then, under a hairline, the bottom line
 * in the largest type on the tile with its one trace control. The confidence meter sits at the
 * right of the title on a wide screen and under the bottom line on a phone. A module that could
 * not run is drawn blocked.
 */
export function ModuleHeader({
  module,
  entry,
  bottomLine,
  owed,
  folder,
  basis,
  about,
  confidence,
  hollow,
  pathway,
  limitations,
  gapRows,
}: {
  module: FrameModule;
  entry?: OutputEntry;
  bottomLine: BottomLineSource;
  /** The module owes a bottom line its handoff does not hold. */
  owed: boolean;
  folder: string;
  /** The basis of the module's figures as its handoff states it. */
  basis?: Basis;
  /** The Bottom line passage when it holds no paragraph to read. */
  hollow?: Section;
  /** What the module says the issuer is (Business & governance only). */
  about?: ReactNode;
  confidence?: ReactNode;
  /** Set for a fixed template (its bottom line is a fixed slot). */
  limitations?: WrittenLimitations;
  /** The gap reader's rows for this module (S3's `readGaps`, with its unfilled slots); the source icon counts them. */
  gapRows?: readonly SourceRow[];
  /** The run's pathway, which names its modules. */
  pathway?: string | null;
}) {
  const blocked = module.state === "Not assessable";
  const stage = stageLine(module);
  // `gapRows`, when given, wins; otherwise the module's own reader rows, its undrawn gauge figures included.
  const rows = gapRows ?? (entry ? headerGapRows(entry, module.id, pathway) : undefined);
  return (
    <Tile
      span={12}
      label={module.name}
      className={cx("cs-mod-card gap-0 sm:p-7", blocked && "border-dashed border-warning-mark")}
    >
      <div className="grid min-w-0 gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,1fr)_auto]">
        <div className="order-1 flex min-w-0 flex-col gap-1.5 lg:col-start-1 lg:row-start-1">
          <TitleRow
            module={module}
            source={rows && <ModuleSourceIcon rows={rows} moduleId={module.id} />}
          />
          {stage && <p className="text-small text-text-small-strong">{stage}</p>}
          {entry && basis && <BasisLine basis={basis} entry={entry} folder={folder} />}
          {about}
        </div>
        {confidence && (
          <div className="order-3 min-w-0 lg:col-start-2 lg:row-start-1">{confidence}</div>
        )}
        <HeaderBottom
          entry={entry}
          bottomLine={bottomLine}
          hollow={hollow}
          owed={owed || blocked}
          fixed={limitations !== undefined}
          folder={folder}
          pathway={pathway}
        />
        {entry && bottomLine && !entry.output.parseError && (
          <Continuation source={bottomLine} entry={entry} folder={folder} pathway={pathway} />
        )}
      </div>
    </Tile>
  );
}

/**
 * One paragraph of a module section: renders openly via `FindingParagraph` (`ShapedNarrative`)
 * with a 3-line visual clamp guardrail for long supporting text and one trace control.
 */
export function ModuleParagraph({
  block,
  entry,
  folder,
  pathway,
}: {
  block: TextBlock;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  /** Retained for caller compatibility; open shaped narrative renders without section disclosure. */
  heading?: string;
}) {
  const run = useContext(RunContext);
  return (
    <FindingParagraph
      block={block}
      trace={heldTraceKey(run, entry, block.line)}
      href={evidencePath(folder, entry, block.line)}
      pathway={pathway}
      clamp={3}
    />
  );
}

/** A table written inside a passage, drawn where the passage draws it. */
function PassageTable({
  table,
  title,
  entry,
  folder,
  pathway,
}: {
  table: Table;
  title: string;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  if (!table.rows.length) return <GapNote>{NO_ROWS}</GapNote>;
  return (
    <PublishedTable
      table={table}
      heading={title}
      drawCell={unitCells(table)}
      traceAt={(line) => traceKey(entry, line)}
      rowHref={(line) => evidencePath(folder, entry, line)}
      pathway={pathway}
    />
  );
}

/**
 * A passage the module wrote with no paragraph to read: it says so, keeps the trace of the Basis
 * it holds, and draws the tables it holds.
 */
function HollowPassage({
  section,
  title,
  entry,
  folder,
  pathway,
}: {
  section: Section;
  title: string;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <GapNote>{NO_TEXT}</GapNote>
      {section.blocks.map((block) =>
        block.type === "text" ? (
          <p
            key={block.line}
            data-trace-item
            className={cx(TRACE_HOST, "flex items-center gap-2 text-small text-text-small-strong")}
          >
            Its basis is with the sources.
            <HeldTrace trace={traceKey(entry, block.line)} label={`Show sources for ${title}`} />
          </p>
        ) : block.type === "table" ? (
          <PassageTable
            key={block.line}
            table={block}
            title={title}
            entry={entry}
            folder={folder}
            pathway={pathway}
          />
        ) : null,
      )}
    </div>
  );
}

/** The passage's blocks: readable paragraphs with their traces, and its tables inline. */
function PassageBlocks({
  section,
  entry,
  folder,
  pathway,
}: {
  section: Section;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const heading = readableTitle(section.heading, undefined, pathway);
  return section.blocks.map((block) =>
    block.type === "text" ? (
      readable(block) && (
        <ModuleParagraph
          key={block.line}
          block={block}
          entry={entry}
          folder={folder}
          pathway={pathway}
          heading={heading}
        />
      )
    ) : block.type === "table" ? (
      <PassageTable
        key={block.line}
        table={block}
        title={heading}
        entry={entry}
        folder={folder}
        pathway={pathway}
      />
    ) : null,
  );
}

function KeyFindings({
  section,
  entry,
  folder,
  pathway,
}: {
  section: Section;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const paragraphs = section.blocks.filter(
    (block): block is TextBlock => block.type === "text" && readable(block),
  );
  const tables = section.blocks.filter((block): block is Table => block.type === "table");
  return (
    <>
      <LeadFindings
        blocks={paragraphs}
        entry={entry}
        folder={folder}
        pathway={pathway}
        heading={KEY_FINDINGS}
      />
      {tables.map((block) => (
        <PassageTable
          key={block.line}
          table={block}
          title={KEY_FINDINGS}
          entry={entry}
          folder={folder}
          pathway={pathway}
        />
      ))}
    </>
  );
}

/**
 * Key findings as numbered claims beside contrary evidence on the counter surface; an owed passage
 * the handoff lacks is drawn as its gap in place.
 */
export function ModuleFindings({
  keyFindings,
  contrary,
  hollow,
  missing,
  entry,
  folder,
  pathway,
}: {
  keyFindings?: Section;
  contrary?: Section;
  hollow: { findings?: Section; contrary?: Section };
  missing: readonly string[];
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const left = keyFindings ?? hollow.findings ?? missing.includes(KEY_FINDINGS);
  const right = contrary ?? hollow.contrary ?? missing.includes(CONTRARY);
  if (!left && !right) return null;
  const tileClass = cx("cs-mod-card self-start", left && right && "cs-mod-findings-pair");
  const hollowOf = (section: Section | undefined, name: string) =>
    section && (
      <HollowPassage
        section={section}
        title={name}
        entry={entry}
        folder={folder}
        pathway={pathway}
      />
    );
  return (
    <>
      {left && (
        <Tile
          span={12}
          className={tileClass}
          label={KEY_FINDINGS}
          title={<Anchor id={ANCHOR.findings}>{KEY_FINDINGS}</Anchor>}
        >
          {keyFindings ? (
            <KeyFindings section={keyFindings} entry={entry} folder={folder} pathway={pathway} />
          ) : (
            (hollowOf(hollow.findings, KEY_FINDINGS) ?? <GapNote>{MISSING_PASSAGE}</GapNote>)
          )}
        </Tile>
      )}
      {right && (
        <Tile
          span={12}
          className={tileClass}
          label={CONTRARY}
          title={
            <Anchor id={ANCHOR.contrary}>
              <span className="whitespace-nowrap">{CONTRARY}</span>
            </Anchor>
          }
          tone={contrary ? "counter" : "plain"}
        >
          {contrary ? (
            <div className="cs-mod-narrative-rows">
              <PassageBlocks section={contrary} entry={entry} folder={folder} pathway={pathway} />
            </div>
          ) : (
            (hollowOf(hollow.contrary, CONTRARY) ?? <GapNote>{MISSING_PASSAGE}</GapNote>)
          )}
        </Tile>
      )}
    </>
  );
}

function CounterBlocks({
  blocks,
  title,
  entry,
  folder,
  pathway,
}: {
  blocks: ModuleNarrative["counterSections"][number]["blocks"];
  title: string;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  return (
    <div className="cs-mod-narrative-rows">
      {blocks.map((block) =>
        block.type === "text" ? (
          <ModuleParagraph
            key={block.line}
            block={block}
            entry={entry}
            folder={folder}
            pathway={pathway}
            heading={title}
          />
        ) : (
          <PassageTable
            key={block.line}
            table={block}
            title={`${title} table`}
            entry={entry}
            folder={folder}
            pathway={pathway}
          />
        ),
      )}
    </div>
  );
}

/**
 * Tier 1 centralized credit narrative (`Key findings` and counter-case) rendered above
 * `<BentoGrid>` on fixed-slot module pages. Returns `null` when both are empty (G-5).
 */
export function ModuleNarrativeBand({
  narrative,
  entry,
  folder,
  pathway,
}: {
  narrative: ModuleNarrative;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const hasFindings = narrative.keyFindings.length > 0;
  const hasCounter = narrative.counterSections.length > 0;
  if (!hasFindings && !hasCounter) return null;

  const findingParagraphs = narrative.keyFindings.filter(
    (block): block is TextBlock => block.type === "text",
  );
  const findingTables = narrative.keyFindings.filter(
    (block): block is Table => block.type === "table",
  );
  const [findingSpan, counterSpan] =
    hasFindings && hasCounter ? ([7, 5] as const) : ([12, 12] as const);
  const singleCounter =
    narrative.counterSections.length === 1 ? narrative.counterSections[0] : undefined;
  const counterTitle = singleCounter ? singleCounter.title : "Counter-case";

  return (
    <section
      aria-label="Findings"
      className="grid min-w-0 grid-cols-1 gap-4 lg:col-span-12 lg:grid-cols-12"
    >
      {hasFindings && (
        <Tile
          span={findingSpan}
          className="cs-mod-card self-start"
          label={KEY_FINDINGS}
          title={<Anchor id={ANCHOR.findings}>{KEY_FINDINGS}</Anchor>}
        >
          {findingParagraphs.length > 0 && (
            <LeadFindings
              blocks={findingParagraphs}
              entry={entry}
              folder={folder}
              pathway={pathway}
              heading={KEY_FINDINGS}
            />
          )}
          {findingTables.map((table) => (
            <PassageTable
              key={table.line}
              table={table}
              title={`${KEY_FINDINGS} table`}
              entry={entry}
              folder={folder}
              pathway={pathway}
            />
          ))}
        </Tile>
      )}
      {hasCounter && (
        <Tile
          span={counterSpan}
          className="cs-mod-card self-start"
          label={counterTitle}
          title={
            <Anchor id={ANCHOR.contrary}>
              <span className={cx(counterTitle === "Contrary evidence" && "whitespace-nowrap")}>
                {counterTitle}
              </span>
            </Anchor>
          }
          tone="counter"
        >
          {singleCounter ? (
            <CounterBlocks
              blocks={singleCounter.blocks}
              title={singleCounter.title}
              entry={entry}
              folder={folder}
              pathway={pathway}
            />
          ) : (
            narrative.counterSections.map((counter) => (
              <div key={counter.section.line} className="grid min-w-0 gap-2">
                <h4 className="text-body font-medium text-text-primary">{counter.title}</h4>
                <CounterBlocks
                  blocks={counter.blocks}
                  title={counter.title}
                  entry={entry}
                  folder={folder}
                  pathway={pathway}
                />
              </div>
            ))
          )}
        </Tile>
      )}
    </section>
  );
}

/** A figure the module declared it could not draw: its title, its reason and its source table. */
export type ChartGap = { title: string; reason: string; line: number };

/** The charts, event lanes and maps the module declared it could not draw, with its reason. */
export function chartGaps(entry: OutputEntry): ChartGap[] {
  const { chartGaps: charts = [], events = [], maps = [] } = entry.output;
  return [...charts, ...events, ...maps].flatMap((item) => {
    const named = [item.title, item.lane, item.name].find((value) => typeof value === "string");
    const title = typeof named === "string" ? named.trim() : "";
    const reason = typeof item.gap === "string" ? eachClauseOnce(item.gap.trim()) : "";
    return title && reason ? [{ title, reason, line: item.table }] : [];
  });
}

const GAP_WORD = /^(Not supplied|Not calculated|Not assessable|Not established|Withheld)\b/i;

/** The module's reason as written; one that cites a source or a register code keeps its word and
 * leaves the rest to Evidence. */
function gapReason(reason: string, pathway?: string | null) {
  if (!containsReference(reason) && !holdsCode(reason)) return readerText(reason, pathway);
  // The module's own words without the clause that cites the source; the source is in Evidence.
  const kept = proseWithoutMachinery(reason, pathway).replace(/[\s,;:\u2013\u2014-]+$/, "");
  if (kept) return `${kept}.`.replace(/\.\.$/, ".");
  return `${GAP_WORD.exec(reason)?.[1] ?? "Not established"}. The reason cites a source, shown in Evidence.`;
}

function GapWell({
  trace,
  label,
  dot = "bg-pastel-amber-ink",
  children,
}: {
  trace: string;
  label: string;
  /** Amber for a limitation; red for a gap, a figure that is not drawn. */
  dot?: string;
  children: ReactNode;
}) {
  return (
    <li
      data-trace-item
      className={cx(
        TRACE_HOST,
        "grid grid-cols-[1.75rem_minmax(0,1fr)_1.75rem] items-start gap-3 border-t border-border-hairline py-3.5",
      )}
    >
      <span aria-hidden="true" className="flex size-7 items-center justify-center">
        <span data-bullet aria-hidden="true" className={cx("size-2 rounded-full", dot)} />
      </span>
      <div className="flex min-w-0 flex-col gap-1">{children}</div>
      <HeldTrace trace={trace} label={label} />
    </li>
  );
}

function ChartGapWell({
  gap,
  entry,
  folder,
  pathway,
}: {
  gap: ChartGap;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  // The title as every other drawn title is: without the file or page it cites.
  const title = readableTitle(gap.title, "This figure", pathway);
  return (
    <GapWell
      trace={traceKey(entry, gap.line)}
      label={`Show sources for ${title}`}
      dot="bg-pastel-red-ink"
    >
      <p className="text-small font-medium text-text-primary first-letter:uppercase">
        {title}: not drawn
      </p>
      <p className="text-caption text-text-small-strong">{gapReason(gap.reason, pathway)}</p>
      {/* The link itself is the 32 px target, not a taller box around a 20 px link. */}
      <Button
        href={evidencePath(folder, entry, gap.line)}
        color="link-gray"
        size="sm"
        className="min-h-8 items-center self-start max-[480px]:min-h-11"
      >
        {`${title}: source table in Evidence`}
      </Button>
    </GapWell>
  );
}

/** Whether the Limitations tile draws anything: a table, an undrawn figure, a hollow passage or an owed one. */
export function limitationsDrawn({
  section,
  hollow,
  owed,
  gaps,
}: {
  section?: Section;
  hollow?: Section;
  owed: boolean;
  gaps: readonly ChartGap[];
}) {
  const { tables, written } = limitationParts(section);
  return tables.length > 0 || gaps.length > 0 || Boolean(hollow) || (owed && !written);
}

/** The Limitations passage's tables, and whether it holds a paragraph to read. */
function limitationParts(section?: Section) {
  const blocks = section?.blocks ?? [];
  return {
    tables: blocks.filter((block): block is Table => block.type === "table"),
    written: blocks.some((block) => block.type === "text" && readable(block)),
  };
}

/**
 * What the Limitations passage holds besides its limitation rows: any table it carries and the
 * figures the module declared it could not draw. The rows themselves are not drawn here (G-8);
 * Evidence > What's missing lists them and the header's source icon counts them.
 */
export function ModuleLimitations({
  section,
  owed,
  gaps,
  entry,
  folder,
  span,
  hollow,
  pathway,
}: {
  section?: Section;
  /** The Limitations passage when it holds no paragraph to read. */
  hollow?: Section;
  owed: boolean;
  gaps: readonly ChartGap[];
  entry: OutputEntry;
  folder: string;
  span: 8 | 12;
  pathway?: string | null;
}) {
  const { tables, written } = limitationParts(section);
  if (!limitationsDrawn({ section, hollow, owed, gaps })) return null;
  const title = "Limitations of this module";
  return (
    <Tile
      span={span}
      className="cs-mod-card self-start"
      label={title}
      title={<Anchor id={ANCHOR.limitations}>{title}</Anchor>}
    >
      <div className="flex flex-col gap-3">
        {hollow ? (
          <HollowPassage
            section={hollow}
            title={title}
            entry={entry}
            folder={folder}
            pathway={pathway}
          />
        ) : (
          owed && !written && !tables.length && <GapNote>{MISSING_PASSAGE}</GapNote>
        )}
        {gaps.length > 0 && (
          <ul className="flex flex-col">
            {gaps.map((gap, at) => (
              <ChartGapWell
                key={`gap-${String(at)}-${String(gap.line)}`}
                gap={gap}
                entry={entry}
                folder={folder}
                pathway={pathway}
              />
            ))}
          </ul>
        )}
        {tables.map((table) => (
          <PassageTable
            key={table.line}
            table={table}
            title={title}
            entry={entry}
            folder={folder}
            pathway={pathway}
          />
        ))}
      </div>
    </Tile>
  );
}

/**
 * One forward link to the module after this one in stage order; nothing after the last. Beside
 * the limitations it is the last row's right third; without them it closes the page full width.
 */
export function NextModule({
  next,
  href,
  wide,
}: {
  next?: FrameModule;
  href: (id: string) => string;
  wide: boolean;
}) {
  if (!next) return null;
  const stage = stageOf(next.id);
  const place = stage.number
    ? `${stage.name} · stage ${String(stage.number)} of ${String(stage.of)}`
    : stage.name;
  // A compact tile that takes its content's height: beside the limitations it is the last
  // row's right third, aligned to its top; without them it closes the page across the row.
  return (
    <a
      href={href(next.id)}
      aria-label={`Next module: ${next.name}`}
      className={cx(
        "group flex min-w-0 items-center justify-between gap-4 self-start rounded-ds-lg border border-border-subtle bg-surface-card p-5 outline-focus-ring hover:border-border-container focus-visible:outline-2 focus-visible:outline-offset-2",
        wide ? "lg:col-span-12" : "lg:col-span-4",
      )}
    >
      <span className="flex min-w-0 flex-col gap-1">
        <span className="text-caption font-medium text-text-small-strong">Next module</span>
        <span className="font-display text-h4 font-medium text-text-primary">{next.name}</span>
        <span className="text-caption text-text-small-strong">
          {place} · {next.state}
        </span>
      </span>
      <span
        aria-hidden="true"
        className="grid size-10 flex-none place-items-center rounded-ds-sm border border-action-subtle-hover bg-surface-selected text-pastel-blue-ink"
      >
        <ArrowRight className="size-4" />
      </span>
    </a>
  );
}
