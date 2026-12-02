import { ArrowRight, ChevronDown } from "@untitledui/icons";
import { Fragment, useContext, useEffect, useId, useState, type ReactNode } from "react";
import { Button } from "@/components/base/buttons/button";
import { ProseTimeline } from "@/components/kit/ProseTimeline";
import { MissingValue } from "@/components/gap/MissingValue";
import { StatusBadge } from "@/components/status/StatusBadge";
import { STATUS_SETS } from "@/components/status/sets";
import { StatusShape } from "@/components/status/shapes";
import type { ModuleState } from "@/pages/library/slice";
import { RunContext } from "@/pages/library/parts/RunContext";
import { TRACE_HOST, TraceControl } from "@/pages/library/parts/TraceControl";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { cx } from "@/utils/cx";
import { FindingParagraph, PublishedTable, readFinding } from "../ReportContent";
import {
  containsReference,
  eachClauseOnce,
  evidencePath,
  readParagraph,
  readerText,
  type OutputEntry,
  type Section,
  type Table,
} from "../publishedReport";
import { traceKey } from "../reportView";
import { richParts } from "../richText";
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

/** One paragraph exactly as written, or the way to read it in Evidence when it cites a source. */
function Prose({
  text,
  href,
  className,
  pathway,
}: {
  text: string;
  href: string;
  className: string;
  pathway?: string | null;
}) {
  const body = readParagraph(text).body;
  if (containsReference(body))
    return (
      <Button href={href} color="link-gray" size="sm" iconTrailing={ArrowRight}>
        Read this passage in Evidence
      </Button>
    );
  return <p className={className}>{richParts(body, (words) => readerText(words, pathway))}</p>;
}

const hasLead = (block: TextBlock) => "lead" in readFinding(block.text);

/** G-4's lead list applies only to a section in which every paragraph carries a Lead line. */
export const allLed = (blocks: readonly TextBlock[]) => blocks.length > 0 && blocks.every(hasLead);

/** The most leads drawn open; the rest sit behind "Read more" (coordinator ruling, 2026-12-02). */
const OPEN_LEADS = 3;

/**
 * The paragraphs that carry a `Lead:` line (G-4): their leads as an always-open numbered list,
 * each with its source icon, and "Read more" opening the full paragraphs in place. A paragraph
 * with no lead is never drawn here (ruling 2026-12-01-lead-less-prose); callers pass a section
 * only when `allLed`. At most three leads are open; the full text holds every paragraph.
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
  const [open, setOpen] = useState(false);
  const listId = useId();
  const run = useContext(RunContext);
  const held = (line: number) => {
    const trace = traceKey(entry, line);
    return run !== null && Object.hasOwn(run.traces, trace) ? trace : null;
  };
  const rows = blocks.flatMap((block) => {
    const finding = readFinding(block.text);
    return "lead" in finding ? [{ block, lead: finding.lead }] : [];
  });
  if (!rows.length) return null;
  return (
    <div className="grid min-w-0 gap-3">
      <ol className="m-0 flex list-none flex-col gap-2 p-0" aria-label={`${heading}, leads`}>
        {rows.slice(0, OPEN_LEADS).map(({ block, lead }, at) => (
          <li
            key={block.line}
            className={`${TRACE_HOST} flex items-start gap-3 rounded-ds-sm border border-border-hairline bg-surface-card px-3 py-2`}
          >
            <span className="font-mono text-small font-medium text-text-link tabular-nums">
              {String(at + 1)}.
            </span>
            <span className="reading-copy min-w-0 flex-1 text-body font-medium text-text-primary">
              {containsReference(lead) ? (
                <Button
                  href={evidencePath(folder, entry, block.line)}
                  color="link-gray"
                  size="sm"
                  iconTrailing={ArrowRight}
                >
                  Read this passage in Evidence
                </Button>
              ) : (
                readerText(lead, pathway)
              )}
            </span>
            <HeldTrace
              trace={traceKey(entry, block.line)}
              label={`Show sources for ${heading.toLowerCase()}`}
            />
          </li>
        ))}
      </ol>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => {
          setOpen((was) => !was);
        }}
        className="min-h-8 w-fit cursor-pointer rounded-ds-xs text-small font-medium text-text-link focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        Read more
      </button>
      <div id={listId} hidden={!open}>
        {open && (
          <ProseTimeline
            label={`${heading}, full text`}
            items={rows.map(({ block }) => ({
              key: String(block.line),
              content: (
                <FindingParagraph
                  block={block}
                  trace={held(block.line)}
                  href={evidencePath(folder, entry, block.line)}
                  pathway={pathway}
                />
              ),
            }))}
          />
        )}
      </div>
    </div>
  );
}

/** The Bottom line's paragraphs when every one carries a lead, else null (drawn as written). */
function ledBottomLine(source: NonNullable<BottomLineSource>, original: TextBlock) {
  const all = [original, ...(source.kind === "passage" ? source.rest : [])];
  return allLed(all) ? all : null;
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
  const trace = traceKey(entry, line);
  const led = ledBottomLine(source, original);
  if (led)
    return (
      <div
        id={ANCHOR.bottomLine}
        tabIndex={-1}
        className="cs-mod-bottom-line grid min-w-0 gap-2 scroll-mt-4 rounded-ds-xs outline-focus-ring focus-visible:outline-2"
      >
        <LeadFindings
          blocks={led}
          entry={entry}
          folder={folder}
          pathway={pathway}
          heading="Bottom line"
        />
      </div>
    );
  return (
    <div
      id={ANCHOR.bottomLine}
      tabIndex={-1}
      className="cs-mod-bottom-line grid min-w-0 gap-2 scroll-mt-4 rounded-ds-xs outline-focus-ring focus-visible:outline-2"
    >
      <FindingParagraph
        block={original}
        trace={run && Object.hasOwn(run.traces, trace) ? trace : null}
        href={evidencePath(folder, entry, line)}
        pathway={pathway}
        // The call of a module whose opening paragraph has no lead stays open (ruling
        // 2026-12-01-lead-less-prose, item 5); a lead is the control for its paragraph.
        disclosure={"lead" in readFinding(original.text) ? "Bottom line" : undefined}
        traceLabel="Show sources for the bottom line"
      />
    </div>
  );
}

/** Whether the viewport is at least `width` wide; wide where the browser cannot say (tests). */
function useWideScreen(width: number) {
  const query = `(min-width: ${String(width)}px)`;
  const read = () =>
    typeof window.matchMedia === "function" ? window.matchMedia(query).matches : true;
  const [wide, setWide] = useState(read);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const list = window.matchMedia(query);
    const sync = () => {
      setWide(list.matches);
    };
    list.addEventListener("change", sync);
    return () => {
      list.removeEventListener("change", sync);
    };
  }, [query]);
  return wide;
}

/**
 * The bottom line's further paragraphs: in full from md; on a phone behind "Read on", so the
 * meter follows the bottom line's first paragraph directly.
 */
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
  const wide = useWideScreen(768);
  // A Bottom line whose paragraphs all carry a lead draws them in its own list (G-4).
  const joined = source.kind === "passage" && allLed([source.block, ...source.rest]);
  const paragraphs =
    source.kind === "passage"
      ? source.rest.map((block) => (
          <FindingParagraph
            key={block.line}
            block={block}
            trace={traceKey(entry, block.line)}
            href={evidencePath(folder, entry, block.line)}
            pathway={pathway}
            disclosure={"lead" in readFinding(block.text) ? "Read on" : undefined}
          />
        ))
      : null;
  if (source.kind !== "passage" || joined || !source.rest.length) return null;
  const place = "order-4 flex min-w-0 flex-col gap-3 lg:col-span-2 lg:row-start-3";
  if (wide) return <div className={place}>{paragraphs}</div>;
  return (
    <details className={cx(place, "group/readon")}>
      <summary className="flex min-h-11 cursor-pointer items-center gap-1 text-small font-medium text-text-link">
        Read on
      </summary>
      <div className="flex flex-col gap-3 pt-2">{paragraphs}</div>
    </details>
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
    return <p className="text-small text-text-secondary">Periods {basis.periods.join(", ")}</p>;
  return (
    <p className="text-small text-text-secondary">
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
        <span className="text-caption text-text-tertiary">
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
        <div className="grid gap-2 text-caption text-text-tertiary">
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

function TitleRow({ module }: { module: FrameModule }) {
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
        <StatusBadge set="Module state" state={module.state} />
      )}
    </div>
  );
}

function LimitationsCount({
  notes,
  evidenceHref,
}: {
  notes: WrittenLimitations;
  evidenceHref?: string;
}) {
  const count = notes.items.length;
  if (!count) return <p className="text-small text-text-secondary">0 limitations</p>;
  return (
    <div className="self-start">
      <LocalTrace
        trace={localTrace("Limitations of this module", {
          limitations: notes.items,
          basis: notes.basis,
        })}
        evidenceHref={evidenceHref}
      >
        {count} {count === 1 ? "limitation" : "limitations"}
      </LocalTrace>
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
  /** Authored limitations for a fixed template. */
  limitations?: WrittenLimitations;
  /** The run's pathway, which names its modules. */
  pathway?: string | null;
}) {
  const blocked = module.state === "Not assessable";
  const stage = stageLine(module);
  return (
    <Tile
      span={12}
      label={module.name}
      className={cx("cs-mod-card gap-0 sm:p-7", blocked && "border-dashed border-warning-mark")}
    >
      <div className="grid min-w-0 gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,1fr)_auto]">
        <div className="order-1 flex min-w-0 flex-col gap-1.5 lg:col-start-1 lg:row-start-1">
          <TitleRow module={module} />
          {stage && <p className="text-small text-text-tertiary">{stage}</p>}
          {entry && basis && <BasisLine basis={basis} entry={entry} folder={folder} />}
          {limitations && (
            <LimitationsCount
              notes={limitations}
              evidenceHref={entry && evidencePath(folder, entry, limitations.firstLine)}
            />
          )}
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

function Paragraph({
  block,
  entry,
  folder,
  pathway,
  heading,
}: {
  block: TextBlock;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
  heading: string;
}) {
  return (
    <FindingParagraph
      block={block}
      trace={traceKey(entry, block.line)}
      href={evidencePath(folder, entry, block.line)}
      pathway={pathway}
      disclosure={heading}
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
            className={cx(TRACE_HOST, "flex items-center gap-2 text-small text-text-secondary")}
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
        <Paragraph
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
  const led = allLed(paragraphs);
  return (
    <>
      {led && (
        <LeadFindings
          blocks={paragraphs}
          entry={entry}
          folder={folder}
          pathway={pathway}
          heading={KEY_FINDINGS}
        />
      )}
      {!led && (
        <ol className="flex flex-col">
          {paragraphs.map((block, at) => (
            <li
              key={block.line}
              className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3 border-t border-border-hairline py-3 first:border-t-0 first:pt-0"
            >
              <span
                aria-hidden="true"
                className="pt-0.5 font-mono text-small font-medium text-text-link tabular-nums"
              >
                {String(at + 1).padStart(2, "0")}
              </span>
              <Paragraph
                block={block}
                entry={entry}
                folder={folder}
                pathway={pathway}
                heading={KEY_FINDINGS}
              />
            </li>
          ))}
        </ol>
      )}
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
  const [leftSpan, rightSpan] = left && right ? ([7, 5] as const) : ([12, 12] as const);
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
          span={leftSpan}
          className="cs-mod-card self-start"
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
          span={rightSpan}
          className={cx("cs-mod-card self-start", contrary && "cs-counter-panel")}
          label={CONTRARY}
          title={<Anchor id={ANCHOR.contrary}>{CONTRARY}</Anchor>}
          tone={contrary ? "counter" : "plain"}
        >
          {contrary ? (
            <PassageBlocks section={contrary} entry={entry} folder={folder} pathway={pathway} />
          ) : (
            (hollowOf(hollow.contrary, CONTRARY) ?? <GapNote>{MISSING_PASSAGE}</GapNote>)
          )}
        </Tile>
      )}
    </>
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
      <p className="text-caption text-text-secondary">{gapReason(gap.reason, pathway)}</p>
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

/**
 * The module's limitations as gap wells, as the module reports them, with any table the passage
 * holds drawn in place; then the figures it declared it could not draw.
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
  summaryLimitation,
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
  /** The module's summary limitation, drawn here when its Limitations passage holds no paragraph. */
  summaryLimitation?: { text: string; line: number };
}) {
  const paragraphs = (section?.blocks ?? []).filter(
    (block): block is TextBlock => block.type === "text" && readable(block),
  );
  const tables = (section?.blocks ?? []).filter((block): block is Table => block.type === "table");
  // The summary's limitation is drawn last unless a drawn paragraph already says the same.
  const said = (words: string) => words.replace(/\s+/g, " ").trim().toLowerCase();
  const summary =
    summaryLimitation &&
    !paragraphs.some(
      ({ text }) =>
        said(readParagraph(text).body) === said(readParagraph(summaryLimitation.text).body),
    )
      ? summaryLimitation
      : undefined;
  if (!paragraphs.length && !tables.length && !owed && !gaps.length && !hollow && !summary)
    return null;
  const title = "Limitations of this module";
  const count = paragraphs.length + gaps.length + (summary ? 1 : 0);
  return (
    <Tile
      span={span}
      className="cs-mod-card self-start"
      label={title}
      title={<Anchor id={ANCHOR.limitations}>{title}</Anchor>}
      kicker="As the module reports them"
    >
      <details open className="cs-mod-limitations group/limits">
        <summary className="flex min-h-8 cursor-pointer list-none items-center justify-between gap-2 rounded-ds-sm px-1 text-caption font-medium text-text-secondary outline-focus-ring hover:text-text-primary focus-visible:outline-2 focus-visible:outline-offset-2 [&::-webkit-details-marker]:hidden">
          <span>
            {count > 0
              ? `${String(count)} ${count === 1 ? "limitation recorded" : "limitations recorded"}`
              : "Recorded limitations"}
          </span>
          <ChevronDown
            aria-hidden="true"
            className="size-4 flex-none text-text-tertiary transition-transform group-open/limits:rotate-180 motion-reduce:transition-none"
          />
        </summary>
        <div className="mt-2 flex flex-col gap-3">
          {hollow ? (
            <HollowPassage
              section={hollow}
              title={title}
              entry={entry}
              folder={folder}
              pathway={pathway}
            />
          ) : (
            owed &&
            !paragraphs.length &&
            !tables.length &&
            !summary && <GapNote>{MISSING_PASSAGE}</GapNote>
          )}
          <ul className="flex flex-col">
            {paragraphs.map((block) => (
              <GapWell
                key={block.line}
                trace={traceKey(entry, block.line)}
                label="Show sources for this limitation"
              >
                <Prose
                  text={block.text}
                  href={evidencePath(folder, entry, block.line)}
                  pathway={pathway}
                  className="text-small text-text-primary"
                />
              </GapWell>
            ))}
            {gaps.map((gap, at) => (
              <ChartGapWell
                key={`gap-${String(at)}-${String(gap.line)}`}
                gap={gap}
                entry={entry}
                folder={folder}
                pathway={pathway}
              />
            ))}
            {summary && (
              <GapWell
                trace={traceKey(entry, summary.line)}
                label="Show sources for this limitation"
              >
                <Prose
                  text={summary.text}
                  href={evidencePath(folder, entry, summary.line)}
                  pathway={pathway}
                  className="text-small text-text-primary"
                />
              </GapWell>
            )}
          </ul>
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
      </details>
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
        <span className="text-caption font-medium text-text-secondary">Next module</span>
        <span className="font-display text-h4 font-medium text-text-primary">{next.name}</span>
        <span className="text-caption text-text-secondary">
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
