import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { Expanding } from "@/components/kit/Expanding";
import { cx } from "@/utils/cx";
import { readParagraph, type Table } from "../../publishedReport";
import { PortfolioLimitsVisual } from "../../visuals/LimitsVisual";
import { publishedTables } from "../../visuals/visualData";
import { DrawingGapTile } from "../ModuleProse";
import { drawingGaps } from "../moduleFrameModel";
import { statedGapLabel } from "../moduleRecordsModel";
import { slotSections } from "./foundation/financialSlots";
import {
  CardFigureTile,
  CardGapTile,
  LaneTile,
  LeadTile,
  TableOrCards,
  TableRegion,
  Trace,
} from "./parts";
import { chartOf, drawsNothing, eventsOf, leadHref, registerTable, uniqueColumnOf } from "./read";
import { sourceOf, writtenTable } from "./written";
import { LeadFrame } from "./kit/LeadFrame";
import { GapChip } from "./kit/marks";
import { ledger, ledgerCells, stance, type Conditions, type LedgerRow } from "./committeeData";
import type { Lead, LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { IN_EVIDENCE } from "./kit/reader";
import { said, saidText, type Said } from "./validationData";

const VISIBLE_ROWS = 8;
/** Roughly how many characters fill one line of a ledger cell. */
const LINE = 56;

/** 32 px targets, 44 px at 480 px and below, the token focus ring (the kit's table button follows these). */
const TARGET =
  "min-h-8 max-[480px]:min-h-11 outline-focus-ring focus-visible:outline-2 focus-visible:outline-offset-2";

/** A disclosure for the rest of a list or text: a marked summary at a real target size. */
function More({
  label,
  className,
  preview,
  children,
}: {
  label: string;
  className?: string;
  preview?: ReactNode;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const root = rootRef.current;
    const content = contentRef.current;
    if (!root || !content) return;

    // A redundant match on this open panel must not reach React Aria's toggle.
    const guardOpenMatch = (event: Event) => {
      if (open && event.target instanceof Node && event.target.contains(content)) {
        event.stopPropagation();
      }
    };

    // React Aria reveals the inner panel synchronously. Chromium can then stop its
    // ancestor walk, so reveal this panel in the same event and bypass its toggle.
    const revealAncestor = (event: Event) => {
      event.stopPropagation();
      if (!open) {
        flushSync(() => {
          setOpen(true);
        });
      }
    };

    root.addEventListener("beforematch", guardOpenMatch, true);
    content.addEventListener("beforematch", revealAncestor);
    return () => {
      root.removeEventListener("beforematch", guardOpenMatch, true);
      content.removeEventListener("beforematch", revealAncestor);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={cx("min-w-0", className)}>
      {!open && preview}
      <Expanding
        summary={open && preview ? "Show less" : label}
        className={preview ? "flex flex-col" : undefined}
        triggerClassName={cx(TARGET, "text-caption", preview ? "order-last" : undefined)}
        open={open}
        onOpenChange={setOpen}
      >
        <div ref={contentRef}>{children}</div>
      </Expanding>
    </div>
  );
}

/**
 * Words clamped to `lines`, with the rest on demand when they overflow: measured where the browser
 * lays text out, by length (about `LINE` characters a line) where it does not (no layout).
 */
function ClampedText({
  words,
  lines,
  className,
}: {
  words: string;
  lines: 1 | 2;
  className?: string;
}) {
  const [long, setLong] = useState(words.length > LINE * lines);
  const watchPreview = useCallback(
    (node: HTMLParagraphElement | null) => {
      if (!node) return undefined;
      const measure = () => {
        setLong(
          node.clientHeight > 0
            ? node.scrollHeight > node.clientHeight + 1
            : words.length > LINE * lines,
        );
      };
      measure();
      if (typeof ResizeObserver === "undefined") return undefined;
      const watcher = new ResizeObserver(measure);
      watcher.observe(node);
      return () => {
        watcher.disconnect();
      };
    },
    [lines, words],
  );
  const textClass = cx("text-small text-text-primary text-pretty wrap-anywhere", className);
  const preview = (
    <p ref={watchPreview} className={cx(textClass, lines === 1 ? "line-clamp-1" : "line-clamp-2")}>
      {words}
    </p>
  );
  return long ? (
    <More label="Show more" className="flex flex-col gap-1" preview={preview}>
      <p className={textClass}>{words}</p>
    </More>
  ) : (
    preview
  );
}

/** A handoff cell as the ledger draws it: clamped words with the rest on demand, or its gap. */
function SaidText({ value, lines, className }: { value: Said; lines: 1 | 2; className?: string }) {
  if (value.kind === "gap") return <GapChip reason={saidText(value)} />;
  if (value.kind === "empty") return <GapChip reason="This page could not read this." />;
  if (value.kind === "evidence")
    return <p className="text-small text-text-small-strong">{IN_EVIDENCE}</p>;
  return <ClampedText words={value.text} lines={lines} className={className} />;
}

/** The Conditions cell exactly as written: one paragraph per cell, never split into parts. */
function ConditionList({ conditions }: { conditions: Conditions }) {
  if (conditions === null) return null;
  return (
    <div className="flex flex-col gap-1.5 border-t border-border-hairline pt-3">
      <h4 className="text-small font-medium text-text-primary">Conditions</h4>
      {conditions.kind === "gap" ? (
        <GapChip reason={`Not supplied: ${conditions.reason}`} />
      ) : (
        conditions.items.map((value, at) => (
          <p
            key={`${String(at)}-${saidText(value)}`}
            data-condition
            className="text-small text-text-small-strong text-pretty wrap-anywhere"
          >
            {value.kind === "text" ? value.text : IN_EVIDENCE}
          </p>
        ))
      )}
    </div>
  );
}

function StanceTile({ props, found }: { props: LeadProps; found: ReturnType<typeof stance> }) {
  if (found.state === "gap") {
    const { reason, line } = found;
    return (
      <SlotGap
        props={props}
        title="Committee stance"
        line={line}
        reason={reason ?? "This page could not read an action bias."}
      />
    );
  }
  const stated = found;
  const conditionRows =
    stated.conditions?.kind === "list"
      ? stated.conditions.items.map((value) => ["Condition", saidText(value)])
      : [];
  return (
    <CardFigureTile
      props={props}
      span={12}
      label="Committee stance"
      kicker="Committee decision"
      title="Committee stance"
      line={stated.line}
      source="the committee stance"
      table={{
        caption: "Action bias, confidence and conditions",
        headers: ["Item", "Value"],
        rows: [
          ["Action bias", stated.word],
          ["Confidence", stated.confidence ?? stated.confidenceGap ?? "Not stated"],
          ...(stated.rationale ? [["Rationale", saidText(stated.rationale)]] : []),
          ...conditionRows,
        ],
      }}
    >
      <div className="flex min-w-0 flex-col gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-h1 text-text-primary wrap-anywhere" data-action-bias={stated.word}>
            {stated.word}
          </p>
          {stated.confidence ? (
            <p className="flex min-w-0 flex-wrap items-center gap-2 text-small text-text-small-strong">
              <span data-confidence-word>{`Confidence ${stated.confidence}`}</span>
            </p>
          ) : (
            <GapChip
              reason={
                stated.confidenceGap ??
                (stated.source === "sentence"
                  ? "The module states no confidence."
                  : "This page could not read a confidence.")
              }
            />
          )}
        </div>
        {stated.rationale && <SaidText value={stated.rationale} lines={2} />}
        <ConditionList conditions={stated.conditions} />
      </div>
    </CardFigureTile>
  );
}

const LABEL = "text-caption font-medium text-text-small-strong";
const CHALLENGE_CAPTION = "Cross-examination, one row per challenged point";
const CHALLENGE_COLUMNS = [
  "Challenged point",
  "Evidence for",
  "Counter-case",
  "Evidence against",
  "What would change the view",
];

function LedgerItem({ row, href }: { row: LedgerRow; href: string }) {
  return (
    <li className="cs-lead-committee-row grid min-w-0 gap-3 sm:grid-cols-2">
      <div className="flex min-w-0 items-start justify-between gap-2 sm:col-span-2">
        <div className="flex min-w-0 flex-col gap-1" data-cell="point">
          <p className={LABEL}>Challenged point</p>
          <SaidText value={row.point} lines={2} className="font-medium" />
        </div>
        <Trace href={href} name={saidText(row.point) || "this challenged point"} />
      </div>
      <div className="flex min-w-0 flex-col gap-1 sm:col-span-2" data-cell="counter">
        <p className={LABEL}>Counter-case</p>
        <SaidText value={row.counterCase} lines={2} />
      </div>
      <div className="flex min-w-0 flex-col gap-1" data-cell="for">
        <p className={LABEL}>Evidence for this point</p>
        <SaidText value={row.evidenceFor} lines={2} />
      </div>
      <div className="flex min-w-0 flex-col gap-1" data-cell="against">
        <p className={LABEL}>Evidence against this point</p>
        <SaidText value={row.evidenceAgainst} lines={2} />
      </div>
      <div className="flex min-w-0 flex-col gap-1 sm:col-span-2" data-cell="change">
        <p className={LABEL}>What would change the view</p>
        <SaidText value={row.wouldChange} lines={1} />
      </div>
    </li>
  );
}

function LedgerTile({
  props,
  found,
  written,
  line,
}: {
  props: LeadProps;
  found: ReturnType<typeof ledger>;
  written: ReturnType<typeof writtenTable>;
  line?: number;
}) {
  if (written)
    return (
      <LeadTile
        span={12}
        label="Challenged points"
        title="Challenged points"
        className="self-start"
        trace={<Trace href={leadHref(props)(line)} name="the cross-examination" />}
      >
        <div className="[&_dl]:gap-y-2 [&_dt]:font-medium [&_dt]:text-text-small-strong [&_dd]:mb-0 sm:[&_dl]:grid-cols-[minmax(8rem,18%)_minmax(0,1fr)]">
          <TableOrCards label="Challenged points" table={written} cardsOnly />
        </div>
      </LeadTile>
    );
  const rows = found.state === "rows" ? found.rows : [];
  const visible = rows.slice(0, VISIBLE_ROWS);
  const rest = rows.slice(VISIBLE_ROWS);
  const href = leadHref(props);
  const gap =
    found.state === "none"
      ? `This page could not read a cross-examined claim${found.reason ? `: ${found.reason}` : ""}.`
      : found.state === "duplicate"
        ? "This page could not read the cross-examination because it appears more than once."
        : "This page could not read the cross-examination of the credit case.";
  if (found.state !== "rows")
    return (
      <SlotGap
        props={props}
        title="Challenged points"
        line={found.state === "none" ? found.line : undefined}
        reason={gap}
      />
    );
  return (
    <CardFigureTile
      props={props}
      span={12}
      label="Challenged points"
      kicker="Cross-examination"
      title="Challenged points"
      line={found.line}
      source="the cross-examination"
      table={{
        caption: CHALLENGE_CAPTION,
        headers: CHALLENGE_COLUMNS,
        rows: rows.map(ledgerCells),
      }}
      wrapTable={() => (
        <TableRegion
          label={CHALLENGE_CAPTION}
          table={{
            head: CHALLENGE_COLUMNS,
            rows: rows.map((row) => {
              const [point, ...cells] = ledgerCells(row);
              const label = point || "Challenged point";
              return { label, cells, end: <Trace href={href(row.line)} name={label} /> };
            }),
            endHeading: "Source",
          }}
        />
      )}
    >
      <div className="flex min-w-0 flex-col gap-4">
        <div data-verdict-gap>
          <GapChip reason="This page could not read a verdict for these claims." />
        </div>
        <ol
          className="flex min-w-0 flex-col gap-4"
          aria-label="Challenged points and their cross-examination"
        >
          {visible.map((row) => (
            <LedgerItem key={row.line} row={row} href={href(row.line)} />
          ))}
        </ol>
        {rest.length > 0 && (
          <More
            label={`Show ${String(rest.length)} more ${rest.length === 1 ? "point" : "points"}`}
          >
            <ol
              start={VISIBLE_ROWS + 1}
              className="mt-4 flex min-w-0 flex-col gap-4"
              aria-label="More challenged points and their cross-examination"
            >
              {rest.map((row) => (
                <LedgerItem key={row.line} row={row} href={href(row.line)} />
              ))}
            </ol>
          </More>
        )}
      </div>
    </CardFigureTile>
  );
}

function SlotGap({
  props,
  title,
  line,
  reason,
}: {
  props: LeadProps;
  title: string;
  line?: number;
  reason: string;
}) {
  return line === undefined ? (
    <CardGapTile span={12} label={title} kicker={title}>
      {reason}
    </CardGapTile>
  ) : (
    <CardFigureTile
      props={props}
      span={12}
      label={title}
      kicker=""
      title={title}
      line={line}
      source={title}
    >
      <GapChip reason={reason} />
    </CardFigureTile>
  );
}

function stanceSlot(props: LeadProps): ModuleSlotContent | null {
  const found = stance(props.entry);
  if (found.state === "gap" && found.line === undefined) return null;
  // The narrative stance remains among the Findings. A structured stance owns its table.
  const lines = found.state === "stated" && found.source === "sentence" ? [] : [found.line];
  return {
    presentation: "tile",
    indicator: found.state === "gap" ? "gap" : undefined,
    sectionLines: slotSections(props.entry, lines),
    content: <StanceTile props={props} found={found} />,
  };
}

function challengeSlot(props: LeadProps): ModuleSlotContent | null {
  const { entry } = props;
  const found = ledger(entry);
  const register =
    found.state === "absent"
      ? registerTable(entry, "T6A.4", ["Bull Claim Attacked", "Bear Counter-Evidence"])
      : undefined;
  const written = register && writtenTable(sourceOf(register), leadHref(props));
  if (found.state === "absent" && !written) {
    const placeholder = registerTable(entry, "T6A.4", ["Item", "Value"]);
    if (placeholder?.rows.length !== 1) return null;
    const [row] = placeholder.rows;
    if (!row) return null;
    const value = said(row.cells[uniqueColumnOf(placeholder, "Value")]);
    if (value.kind !== "gap") return null;
    return {
      presentation: "tile",
      indicator: "gap",
      sectionLines: slotSections(entry, [row.line]),
      content: (
        <SlotGap props={props} title="Challenged points" line={row.line} reason={value.reason} />
      ),
    };
  }
  const line = register?.line ?? ("line" in found ? found.line : undefined);
  return {
    presentation: "tile",
    indicator: found.state === "rows" || written ? undefined : "gap",
    sectionLines: slotSections(entry, [line]),
    content: <LedgerTile props={props} found={found} written={written} line={line} />,
  };
}

function proseGapSlot(
  props: LeadProps,
  title: string,
  kind: "figures" | "events",
): ModuleSlotContent | null {
  const { entry, run } = props;
  const gap = drawingGaps(entry, run.pathway).find(
    (item) =>
      item.kind === kind &&
      item.title.toLowerCase() === title.toLowerCase() &&
      item.blocks.some(({ text }) => statedGapLabel(readParagraph(text).body)),
  );
  if (!gap) return null;
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: [gap.line],
    content: (
      <DrawingGapTile gap={gap} entry={entry} folder={run.folder} span={12} pathway={run.pathway} />
    ),
  };
}

const LIMITS = "Portfolio limits";

function portfolioSlot(props: LeadProps): ModuleSlotContent | null {
  const { entry } = props;
  const chart = chartOf(entry, LIMITS);
  if (chart.state === "ready" && chart.descriptor.kind === "limits") {
    return {
      presentation: "tile",
      sectionLines: slotSections(entry, [chart.table.line]),
      content: (
        <LeadTile span={12} label={LIMITS} className="cs-mod-card">
          <PortfolioLimitsVisual
            output={{
              ...entry.output,
              charts: [chart.descriptor],
              chartGaps: [],
              events: [],
              maps: [],
            }}
            sections={entry.sections}
            headingLevel="h3"
            evidenceHref={leadHref(props)}
          />
        </LeadTile>
      ),
    };
  }
  if (chart.state === "absent")
    return (
      proseGapSlot(props, LIMITS, "figures") ??
      slotPassages(props, ["chart data: portfolio limits"])
    );

  const gap =
    chart.state === "gap"
      ? entry.output.chartGaps?.find(({ title }) => title === LIMITS)
      : undefined;
  const table =
    "table" in chart ? chart.table : gap && publishedTables(entry.sections).get(gap.table);
  const limit = said(table?.rows.length === 1 ? table.rows[0]?.[0] : undefined);
  const reason =
    chart.state === "gap"
      ? chart.reason
      : limit.kind === "gap"
        ? limit.reason
        : "The portfolio limits could not be checked against the mandate for this run.";
  const line = (limit.kind === "gap" ? table?.rowLines?.[0] : table?.line) ?? gap?.table;
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: slotSections(entry, [line]),
    content: <SlotGap props={props} title={LIMITS} line={line} reason={reason} />,
  };
}

const WATCH = "Decision and watch";
const UNDATED = "Undated decision watchlist";

/** Keep the published watch gap's wording and cite the written row when it is identifiable. */
function datedWatchGap(props: LeadProps): ModuleSlotContent | null {
  const { entry, run } = props;
  const descriptor = entry.output.events?.find(({ lane }) => lane === WATCH);
  if (typeof descriptor?.gap !== "string" || !descriptor.gap.trim()) return null;
  const table = publishedTables(entry.sections).get(descriptor.table);
  if (table?.rows.length !== 1) return null;
  const [row] = table.rows;
  const line = table.rowLines?.[0];
  if (!row || line === undefined) return null;
  const missingEvent = ["Event date", "Event"].every(
    (header) => said(row[uniqueColumnOf(table, header)]).kind === "gap",
  );
  const lane = missingEvent ? eventsOf(entry, WATCH) : null;
  if (lane?.state !== "gap") return null;
  return {
    presentation: "tile",
    indicator: "gap",
    sectionLines: slotSections(entry, [line]),
    content: (
      <LaneTile
        lane={{ ...lane, line }}
        span={12}
        label={WATCH}
        title={WATCH}
        href={leadHref(props)}
        asOf={run.asOf}
      />
    ),
  };
}

function watchSlot(props: LeadProps): ModuleSlotContent | null {
  const watch = datedWatchGap(props) ?? datedSlot(props, WATCH, WATCH);
  const dated =
    watch?.presentation === "tile" ? watch : (proseGapSlot(props, WATCH, "events") ?? watch);
  const tables = props.entry.sections
    .filter(({ heading }) => heading.toLowerCase() === UNDATED.toLowerCase())
    .flatMap(({ blocks }) => blocks.filter((block): block is Table => block.type === "table"));
  const [only] = tables;
  const undated = only && tables.length === 1 && writtenTable(sourceOf(only), leadHref(props));
  if (!undated) return dated;
  return {
    presentation: "tile",
    indicator: dated?.indicator ?? (dated ? undefined : "gap"),
    sectionLines: [...(dated?.sectionLines ?? []), ...slotSections(props.entry, [only.line])],
    content: (
      <div className="grid min-w-0 gap-6">
        {dated?.presentation === "tile" ? (
          dated.content
        ) : dated ? (
          <LeadTile label={WATCH} title={WATCH} span={12} className="cs-mod-card">
            {dated.content}
          </LeadTile>
        ) : (
          <SlotGap props={props} title={WATCH} reason="not in this run" />
        )}
        <LeadTile label={UNDATED} title={UNDATED} span={12} className="cs-mod-card">
          <TableOrCards label={UNDATED} table={undated} />
        </LeadTile>
      </div>
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  {
    id: "committee-stance",
    size: "table",
    label: "Committee stance",
    title: "Committee stance",
    read: stanceSlot,
  },
  {
    id: "challenged-points",
    size: "table",
    label: "Challenged points",
    title: "Challenged points",
    read: challengeSlot,
  },
  { id: "portfolio-limits", size: "list", label: LIMITS, title: LIMITS, read: portfolioSlot },
  { id: "decision-watch", size: "list", label: WATCH, title: WATCH, read: watchSlot },
];

/** The standalone lead shares its two decisions with the fixed Modules page. */
function Committee(props: LeadProps) {
  return (
    <LeadFrame props={props}>
      <div className="min-w-0 self-start lg:col-span-12">
        {stanceSlot(props)?.content ?? (
          <StanceTile props={props} found={{ state: "gap", reason: null }} />
        )}
      </div>
      <div className="min-w-0 self-start lg:col-span-12">
        {challengeSlot(props)?.content ?? (
          <LedgerTile props={props} found={{ state: "absent" }} written={undefined} />
        )}
      </div>
    </LeadFrame>
  );
}

export const CommitteeLead: Lead = Committee;
CommitteeLead.draws = [];
CommitteeLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (props) => (drawsNothing(props.entry) ? null : slot.read(props)),
}));
