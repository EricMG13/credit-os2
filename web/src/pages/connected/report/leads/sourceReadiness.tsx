import { moduleName } from "../../api";
import { PublishedTable } from "../../ReportContent";
import { evidencePath } from "../../publishedReport";
import { traceKey } from "../../reportView";
import { slotSections } from "./foundation/financialSlots";
import { FigureTile } from "./kit/LeadFrame";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { LeadFigure, Trace } from "./parts";
import { drawsNothing, leadHref } from "./read";
import {
  MARKS,
  overallReadiness,
  readinessEvidence,
  sourceReadiness,
  type ReadinessMark,
  type ReadinessRow,
} from "./sourceReadinessData";
import type { Lead, LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

const OVERALL = "Overall source readiness";
const AREAS = "Readiness by area";
const EVIDENCE = "Key evidence located and conflicts";

// The state columns of the matrix, by their grid line in a wide report rail; the last two lines hold the
// reason, and "other" has a column only when a row states a word the page does not know.
const COLUMN: Record<ReadinessMark, string> = {
  ready: "@min-[52rem]:col-start-2",
  limited: "@min-[52rem]:col-start-3",
  conditional: "@min-[52rem]:col-start-4",
  blocked: "@min-[52rem]:col-start-5",
  other: "@min-[52rem]:col-start-6",
};
const COLUMNS = {
  four: "@min-[52rem]:grid-cols-[minmax(9rem,1.1fr)_repeat(4,minmax(0,1fr))_minmax(12rem,2fr)]",
  five: "@min-[52rem]:grid-cols-[minmax(9rem,1.1fr)_repeat(5,minmax(0,1fr))_minmax(12rem,2fr)]",
} as const;
const REASON_AT = { four: "@min-[52rem]:col-start-6", five: "@min-[52rem]:col-start-7" } as const;
const HEAD: Record<ReadinessMark, string> = {
  ready: "Ready",
  limited: "Ready with limitations",
  conditional: "Conditional",
  blocked: "Blocked or not ready",
  other: "Other",
};

const SHAPE: Record<ReadinessMark, string> = {
  ready: "dot",
  limited: "half-dot",
  conditional: "ring",
  blocked: "slash",
  other: "neutral",
};

/** The state as a shape, so that colour is never what tells ready from not ready. */
function ReadinessMarkShape({ mark }: { mark: ReadinessMark }) {
  const primary = mark === "ready" || mark === "limited";
  const stroke = primary ? "stroke-chart-1" : "stroke-warning-mark";
  return (
    <svg
      viewBox="0 0 16 16"
      width="16"
      height="16"
      aria-hidden="true"
      data-shape={SHAPE[mark]}
      className="block flex-none"
    >
      {mark === "ready" && <circle cx="8" cy="8" r="6.5" className="fill-chart-1" />}
      {mark === "limited" && (
        <>
          <circle cx="8" cy="8" r="6" strokeWidth="1.5" fill="none" className={stroke} />
          <path d="M8 1.5 A6.5 6.5 0 0 0 8 14.5 Z" className="fill-chart-1" />
        </>
      )}
      {mark === "conditional" && (
        <circle cx="8" cy="8" r="6" strokeWidth="2" fill="none" className={stroke} />
      )}
      {mark === "blocked" && (
        <>
          <circle cx="8" cy="8" r="6" strokeWidth="2" fill="none" className={stroke} />
          <line x1="3.8" y1="12.2" x2="12.2" y2="3.8" strokeWidth="2" className={stroke} />
        </>
      )}
      {mark === "other" && (
        <rect
          x="2.5"
          y="2.5"
          width="11"
          height="11"
          rx="2"
          strokeWidth="1.5"
          fill="none"
          className="stroke-text-tertiary"
        />
      )}
    </svg>
  );
}

type Layout = keyof typeof COLUMNS;

function MatrixHead({ layout, reasonHeader }: { layout: Layout; reasonHeader: string }) {
  const marks = MARKS.slice(0, layout === "five" ? 5 : 4);
  return (
    <div
      aria-hidden="true"
      className={`hidden gap-x-3 border-b border-border-hairline pb-2 text-caption text-text-tertiary @min-[52rem]:grid ${COLUMNS[layout]}`}
    >
      <span>Area</span>
      {marks.map((mark) => (
        <span key={mark}>{HEAD[mark]}</span>
      ))}
      <span>{reasonHeader}</span>
    </div>
  );
}

function MatrixRow({ row, layout, href }: { row: ReadinessRow; layout: Layout; href: string }) {
  return (
    <li
      className={`grid min-h-11 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 border-b border-border-hairline py-2.5 last:border-b-0 @min-[52rem]:min-h-10 @min-[52rem]:gap-y-0 ${COLUMNS[layout]}`}
    >
      <span className="min-w-0 text-small font-medium wrap-anywhere text-text-primary @min-[52rem]:row-span-2 @min-[52rem]:row-start-1">
        {row.area}
      </span>
      <span
        data-state={row.mark}
        className={`flex min-w-0 items-center gap-2 text-small text-text-primary @min-[52rem]:row-start-1 ${COLUMN[row.mark]}`}
      >
        <ReadinessMarkShape mark={row.mark} />
        <span className="wrap-anywhere">{row.word}</span>
      </span>
      {row.hold && (
        <span
          data-hold
          className={`col-span-2 min-w-0 text-caption wrap-anywhere text-text-secondary @min-[52rem]:col-span-1 @min-[52rem]:row-start-2 @min-[52rem]:mt-0.5 ${COLUMN[row.mark]}`}
        >
          {row.hold}
        </span>
      )}
      <div
        className={`col-span-2 flex min-w-0 items-center justify-between gap-2 text-small text-text-secondary @min-[52rem]:col-span-1 @min-[52rem]:row-span-2 @min-[52rem]:row-start-1 ${REASON_AT[layout]}`}
      >
        <span className="min-w-0 wrap-anywhere">{row.reason}</span>
        <Trace href={href} name={row.area} />
      </div>
    </li>
  );
}

function overallSlot(lead: LeadProps): ModuleSlotContent | null {
  const result = overallReadiness(lead.entry);
  if (!result) return null;
  return {
    presentation: "tile",
    sectionLines: slotSections(lead.entry, [result.line]),
    content: (
      <FigureTile
        props={lead}
        span={12}
        label={OVERALL}
        kicker={moduleName(lead.entry.output.module, lead.run.pathway)}
        title={OVERALL}
        line={result.line}
        source="the overall readiness determination"
        table={{ caption: OVERALL, headers: result.headers, rows: [result.cells] }}
        sourcePane
      >
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-small text-text-primary">
          <ReadinessMarkShape mark={result.mark} />
          <span className="font-medium">{result.word}</span>
          {result.context && <span className="text-text-secondary">{result.context}</span>}
        </div>
      </FigureTile>
    ),
  };
}

function areaSlot(lead: LeadProps): ModuleSlotContent | null {
  const result = sourceReadiness(lead.entry);
  if (!result) return null;
  const { rows, reasonHeader } = result;
  const layout: Layout = rows.some(({ mark }) => mark === "other") ? "five" : "four";
  const holds = rows.some(({ hold }) => hold !== null);
  const href = leadHref(lead);
  return {
    presentation: "tile",
    sectionLines: slotSections(lead.entry, [result.line]),
    content: (
      <LeadFigure
        span={12}
        label={AREAS}
        title={AREAS}
        table={{
          head: ["Area", "Readiness", reasonHeader, ...(holds ? ["On hold"] : [])],
          rows: rows.map((row) => ({
            label: row.area,
            cells: [row.word, row.reason, ...(holds ? [row.hold] : [])],
            end: <Trace href={href(row.line)} name={row.area} />,
          })),
          endHeading: "Source",
        }}
        figure={
          <div className="@container">
            <MatrixHead layout={layout} reasonHeader={reasonHeader} />
            <ul aria-label={AREAS} className="flex flex-col">
              {rows.map((row) => (
                <MatrixRow key={row.line} row={row} layout={layout} href={href(row.line)} />
              ))}
            </ul>
          </div>
        }
      />
    ),
  };
}

function evidenceSlot(lead: LeadProps): ModuleSlotContent | null {
  const table = readinessEvidence(lead.entry);
  if (!table) return null;
  return {
    sectionLines: slotSections(lead.entry, [table.line]),
    content: (
      <PublishedTable
        table={table}
        heading={`${EVIDENCE} table`}
        pathway={lead.run.pathway}
        traceAt={(line) => traceKey(lead.entry, line)}
        rowHref={(line) => evidencePath(lead.run.folder, lead.entry, line)}
        region
      />
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  { id: "overall", label: "Overall", title: OVERALL, read: overallSlot },
  { id: "readiness", label: "By area", title: AREAS, read: areaSlot },
  { id: "source-evidence", label: "Evidence", title: EVIDENCE, read: evidenceSlot },
  {
    id: "source-dates",
    label: "Dates",
    title: "Source dates",
    read: (lead) => datedSlot(lead, "Sources", "Source dates"),
  },
  {
    id: "findings",
    label: "Findings",
    title: "Findings",
    read: (lead) =>
      slotPassages(lead, [
        "key findings",
        "analytical read-through",
        "contrary evidence",
        "contrary evidence and what would change the view",
      ]),
  },
];

/** Source readiness: which areas the evidence supports, in the states the handoff states. */
export const SourceReadinessLead: Lead = () => null;
SourceReadinessLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
