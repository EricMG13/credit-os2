import { ArrowRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { BentoCard } from "@/components/kit/Bento";
import { cx } from "@/utils/cx";
import { FindingParagraph } from "../ReportContent";
import { evidencePath, readParagraph, readerText, type OutputEntry } from "../publishedReport";
import { traceKey } from "../reportView";
import { richParts } from "../richText";
import { typedModuleTable } from "./ModuleTable";
import { Anchor, ANCHOR, HeldTrace } from "./ModuleFrame";
import type { ModuleSlot, ModuleSlotContent } from "./leads/types";
import type { DrawingGap, ProseSection } from "./moduleFrameModel";
import { proseWithoutMachinery, statedGapLabel } from "./moduleRecordsModel";
import { useFilteredOut } from "./leads/foundation/periodKind";
import { GapNote, Tile } from "./overview/Tile";
import { TRACE_HOST } from "@/pages/library/parts/TraceControl";

/** A section this long reads in two columns on a wide screen; a shorter one shares its row. */
const LONG = 180;

type Placed = { prose: ProseSection; span: 6 | 12; measured?: true };

const isShort = (item: ProseSection) => item.words <= LONG && !item.typed.length;
/** Two short sections share a row only when their lengths are alike, so neither tile is mostly empty. */
const alike = (a: ProseSection, b: ProseSection) =>
  Math.max(a.words, b.words) <= 1.6 * Math.max(1, Math.min(a.words, b.words));

/**
 * Short sections of similar length pair up side by side; a long one takes the row; a short one
 * left alone takes the row too, its lines held to the reading measure inside the tile (`measured`).
 */
export function placeProse(prose: readonly ProseSection[]): Placed[] {
  const placed: Placed[] = [];
  let open: Placed | null = null;
  for (const item of prose) {
    if (!isShort(item)) {
      open = null;
      placed.push({ prose: item, span: 12 });
      continue;
    }
    if (open && alike(open.prose, item)) {
      open.span = 6;
      delete open.measured;
      placed.push({ prose: item, span: 6 });
      open = null;
      continue;
    }
    open = { prose: item, span: 12, measured: true };
    placed.push(open);
  }
  return placed;
}

function TypedTables({
  prose,
  entry,
  pathway,
}: {
  prose: ProseSection;
  entry: OutputEntry;
  pathway?: string | null;
}) {
  return prose.typed.map((table) => (
    <div key={table.line} className="min-w-0">
      {typedModuleTable(
        entry.output.module,
        prose.section.heading,
        table,
        (line) => traceKey(entry, line),
        pathway,
      )}
    </div>
  ));
}

function ProseTile({
  placed,
  entry,
  folder,
  pathway,
}: {
  placed: Placed;
  entry: OutputEntry;
  folder: string;
  pathway?: string | null;
}) {
  const { prose, span, measured } = placed;
  const id = ANCHOR.section(prose.section.line);
  // A section of typed tables only: the tables carry their own headings and regions, so the
  // tile has no title and takes another name where theirs would repeat it.
  if (!prose.paragraphs.length)
    return (
      <Tile span={12} label={`${prose.title} table`} className="self-start">
        <div id={id} tabIndex={-1} className="grid min-w-0 gap-4 outline-none">
          <TypedTables prose={prose} entry={entry} pathway={pathway} />
        </div>
      </Tile>
    );
  const columns = span === 12 && prose.words > LONG;
  return (
    <Tile
      span={span}
      className="self-start"
      label={prose.title}
      title={
        <Anchor id={id}>
          <span className="first-letter:uppercase">{prose.title}</span>
        </Anchor>
      }
    >
      <div className={cx("min-w-0", columns ? "gap-x-10 xl:columns-2 [&>*]:mb-4" : "grid gap-4")}>
        {prose.paragraphs.map((block) => (
          <div
            key={block.line}
            className={cx("break-inside-avoid", !measured && "[&_.reading-copy]:max-w-none")}
          >
            <FindingParagraph
              block={block}
              trace={traceKey(entry, block.line)}
              href={evidencePath(folder, entry, block.line)}
              pathway={pathway}
              disclosure={prose.title}
            />
          </div>
        ))}
      </div>
      <TypedTables prose={prose} entry={entry} pathway={pathway} />
    </Tile>
  );
}

/** The module's other reader sections as prose tiles, in handoff order. */
export function ProseTiles({
  prose,
  entry,
  folder,
  pathway,
}: {
  prose: readonly ProseSection[];
  entry: OutputEntry;
  folder: string;
  /** The run's pathway, which names its modules in the tables. */
  pathway?: string | null;
}) {
  return placeProse(prose).map((placed) => (
    <ProseTile
      key={placed.prose.section.line}
      placed={placed}
      entry={entry}
      folder={folder}
      pathway={pathway}
    />
  ));
}

/** A visual the module said it could not draw: its own words, in the visual's place. */
export function DrawingGapTile({
  gap,
  entry,
  folder,
  span,
  pathway,
}: {
  gap: DrawingGap;
  entry: OutputEntry;
  folder: string;
  span: 6 | 12;
  pathway?: string | null;
}) {
  return (
    <Tile
      span={span}
      className="self-start"
      label={gap.title}
      title={<span className="first-letter:uppercase">{gap.title}</span>}
    >
      {gap.blocks.map((block) => {
        const text = proseWithoutMachinery(readParagraph(block.text).body, pathway);
        // The module's words as written; hatched only where they state a gap.
        const words = text ? (
          richParts(text, (words) => readerText(words, pathway))
        ) : (
          <Button
            href={evidencePath(folder, entry, block.line)}
            color="link-gray"
            size="sm"
            iconTrailing={ArrowRight}
          >
            Read this passage in Evidence
          </Button>
        );
        return (
          <div key={block.line} className={`${TRACE_HOST} flex items-start gap-2`}>
            <div className="min-w-0 flex-1">
              {text && statedGapLabel(text) ? (
                <GapNote>{words}</GapNote>
              ) : (
                <p className="reading-copy text-body text-text-secondary">{words}</p>
              )}
            </div>
            <HeldTrace
              trace={traceKey(entry, block.line)}
              label={`Show sources for ${gap.title}`}
            />
          </div>
        );
      })}
    </Tile>
  );
}

/**
 * Draw one declared slot as a bento card (§1.9.7). A slot whose reader returned nothing draws
 * nothing (§1.9.6): the module header counts it and Evidence › What's missing lists it.
 */
export function FixedSlot({
  slot,
  filled,
}: {
  slot: ModuleSlot;
  filled: ModuleSlotContent | null;
}) {
  // G-28: a card the chip leaves with no figures is not drawn, title included (§1.9.6).
  const filteredOut = useFilteredOut(filled);
  if (!filled || filteredOut) return null;
  const expandable = slot.size === "chart" || slot.size === "table";
  const own = filled.presentation === "tile";
  return (
    // A tile the slot draws names its own region; a card that cannot expand then takes no second
    // name (a named card inside a named tile would be two regions of one name).
    <BentoCard
      size={slot.size}
      title={own && !expandable ? "" : slot.title}
      expandable={expandable}
    >
      <div
        id={ANCHOR.slot(slot.id)}
        tabIndex={-1}
        className="grid min-w-0 scroll-mt-4 gap-4 rounded-ds-sm focus-visible:outline-2 focus-visible:outline-focus"
      >
        {!own && (
          <h3 className="text-h4 font-medium text-balance text-text-primary">{slot.title}</h3>
        )}
        {filled.content}
      </div>
    </BentoCard>
  );
}
