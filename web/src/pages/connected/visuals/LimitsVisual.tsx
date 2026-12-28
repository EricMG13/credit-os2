import type { ReactNode } from "react";
import { GapPanel } from "@/components/gap/GapPanel";
import { ChartQualifications } from "./ChartQualifications";
import { chartsWithQualifications } from "./drawnQualifications";
import { ChartTable } from "@/components/chart/ChartTable";
import { ChartWithTable } from "@/components/chart/ChartWithTable";
import { TRACE_HOST } from "@/pages/library/parts/TraceControl";
import { containsReference, readerText, unitLabel } from "../publishedReport";
import { PublishedSource } from "../report/PublishedTrace";
import {
  usePortfolioBasis,
  usePortfolioBasisFailed,
  usePortfolioBasisLoading,
} from "../report/PortfolioBasis";
import { portfolioLimits } from "./PortfolioLimits";
import { edgeMap } from "./EdgeMap";
import { eventLane } from "./EventLane";
import {
  chartTable,
  items,
  publishedTables,
  record,
  word,
  type Frame,
  type Refuse,
  type SourceTable,
} from "./visualData";

type Drawing = { descriptor: Record<string, unknown>; category: "chart" | "event" | "map" };

type DrawChart = (
  table: SourceTable,
  descriptor: Record<string, unknown>,
  frame: Frame,
  refuse: Refuse,
) => ReactNode;

const NOUN: Record<Drawing["category"], string> = {
  chart: "chart",
  event: "event list",
  map: "map",
};

function byCategory(
  output: Record<string, unknown>,
  key: string,
  category: Drawing["category"],
): Drawing[] {
  return items(output[key]).map((raw) => ({ descriptor: record(raw), category }));
}

function compareLines(a: Drawing, b: Drawing) {
  return (
    (typeof a.descriptor.table === "number" ? a.descriptor.table : 0) -
    (typeof b.descriptor.table === "number" ? b.descriptor.table : 0)
  );
}

function drawingChart({
  category,
  descriptor,
  published,
  basis,
  link,
  table,
  frame,
  drawChart,
}: {
  category: Drawing["category"];
  descriptor: Record<string, unknown>;
  published: Record<string, unknown>;
  basis: ReturnType<typeof usePortfolioBasis>;
  link: string | undefined;
  table: SourceTable;
  frame: Frame;
  drawChart?: DrawChart;
}) {
  let chart: ReactNode;
  // Every refusal names its cause; these words stand only if one did not.
  let cause = "this page cannot draw its table";
  const refuse = (found: string) => {
    cause = found;
    return null;
  };
  if (category === "chart") {
    const attested =
      descriptor.kind === "limits" &&
      link &&
      basis &&
      basis.output === published.id &&
      basis.sha256 === published.sha256 &&
      basis.tableLines.includes(table.line);
    chart = attested
      ? portfolioLimits(table, basis, frame)
      : (drawChart?.(table, descriptor, frame, refuse) ?? null);
  } else {
    const drawing =
      category === "event" ? eventLane(table, undefined, refuse) : edgeMap(table, { refuse });
    chart =
      drawing === null ? null : (
        <ChartWithTable {...frame} chart={drawing} table={chartTable(table)} />
      );
  }
  return { chart, refusal: `The ${NOUN[category]} is not drawn because ${cause}.` };
}

interface Entry {
  first: boolean;
  draw: (wide: string) => ReactNode;
}

/** Which cards span both columns: each primary card, and a card left alone in its row. */
function widths(firsts: boolean[]) {
  const wide: boolean[] = [];
  let column = 0;
  firsts.forEach((first, at) => {
    const alone = column === 0 && at === firsts.length - 1;
    wide.push(first || alone);
    column = first || alone ? 0 : 1 - column;
  });
  return wide;
}

function entry(first: boolean, draw: Entry["draw"]): Entry {
  return { first, draw };
}

function tableLine(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0 ? value : undefined;
}

/** Why a drawing with no stated gap of its own has nothing to set out; empty when it has. */
function unplaceable(
  category: Drawing["category"],
  title: string,
  line: number | undefined,
  found: boolean,
) {
  const cause = !title
    ? "it has no title"
    : line === undefined
      ? "it names no table"
      : found
        ? ""
        : "its table is missing or cannot be read";
  return cause && `The ${NOUN[category]} is not drawn because ${cause}.`;
}

/** The module's own gap words; where they cite a source, its leading words and the way to Evidence. */
function statedGap(gap: string, evidence: boolean) {
  const lead = /^(Not supplied|Not calculated|Not assessable|Not established|Withheld)\b/i;
  return evidence && containsReference(gap)
    ? `${lead.exec(gap)?.[1] ?? "Not established"}. See Evidence.`
    : readerText(gap);
}

export interface LegacyVisualsProps {
  output: unknown;
  sections?: unknown;
  evidenceHref?: (line: number) => string;
  primary?: string;
  cards?: boolean;
  /** Keep the reader's evidence filtering, and suppress trace controls in print. */
  print?: boolean;
  /** The figure titles' heading level; h4 unless the figures sit directly under an h2. */
  headingLevel?: "h3" | "h4";
}

export function LegacyVisualsBase({
  output,
  sections,
  evidenceHref,
  primary,
  cards,
  print = false,
  headingLevel: Heading = "h4",
  drawChart,
}: LegacyVisualsProps & { drawChart?: DrawChart }) {
  const published = record(output);
  const basis = usePortfolioBasis();
  const loading = usePortfolioBasisLoading();
  const failed = usePortfolioBasisFailed();
  const sourceSections = sections ?? published.sections;
  const tables = publishedTables(sourceSections);
  const qualified = new Set(chartsWithQualifications(published, sourceSections));
  const drawings = [
    ...byCategory(published, "charts", "chart"),
    ...byCategory(published, "chartGaps", "chart"),
    ...byCategory(published, "events", "event"),
    ...byCategory(published, "maps", "map"),
  ].sort((a, b) => {
    if (primary && a.descriptor.title === primary && b.descriptor.title !== primary) return -1;
    if (primary && b.descriptor.title === primary && a.descriptor.title !== primary) return 1;
    return compareLines(a, b);
  });
  const box = cards ? " rounded-xl border border-border-hairline bg-surface-card p-5" : "";
  const entries = drawings.map(({ descriptor, category }, at): Entry => {
    const written = word(descriptor.title ?? descriptor.lane ?? descriptor.name);
    const title = written || `Untitled ${NOUN[category]}`;
    const line = tableLine(descriptor.table);
    const publishedTable = line === undefined ? undefined : tables.get(line);
    const gap = word(descriptor.gap);
    // A drawing that cannot be set out keeps its place and says why; it is never dropped.
    const absent = gap ? "" : unplaceable(category, written, line, publishedTable !== undefined);
    // A line that names no readable table is no source to link to.
    const link = line === undefined || (!gap && !publishedTable) ? undefined : evidenceHref?.(line);
    const actions =
      link && !print ? (
        <PublishedSource href={link} name={title}>
          Source table
        </PublishedSource>
      ) : undefined;
    const first = cards === true && primary !== undefined && title === primary;
    // An untitled drawing adds its position, so two of them never share a key.
    const key = [category, title, String(line), ...(written ? [] : [at])].join("-");
    if (gap || absent || line === undefined || !publishedTable) {
      return entry(first, (wide) => (
        <section
          data-trace-item={actions ? true : undefined}
          key={key}
          className={`${TRACE_HOST} grid min-w-0 gap-2${box}${wide}`}
        >
          <Heading className="font-display text-h4 first-letter:uppercase">{title}</Heading>
          <GapPanel role="note" reason={absent || statedGap(gap, Boolean(link) || print)} />
          {actions}
        </section>
      ));
    }
    const table: SourceTable = {
      ...publishedTable,
      evidenceInDrawer: Boolean(link) || print,
      rowSource:
        !print && evidenceHref
          ? (at: number, label: string) => (
              <PublishedSource
                href={evidenceHref(at)}
                name={label}
                linkLabel={`Show sources for ${label}`}
              >
                Source row
              </PublishedSource>
            )
          : undefined,
    };
    const note =
      descriptor.unit === "x" ? "x (times)" : unitLabel(word(descriptor.unit)) || undefined;
    const frame = { title, note, actions, as: Heading };
    const { chart, refusal } = drawingChart({
      category,
      descriptor,
      published,
      basis,
      link,
      table,
      frame,
      drawChart,
    });
    const limits = category === "chart" && descriptor.kind === "limits";
    return entry(first, (wide) => (
      <div
        data-trace-item={!chart && actions ? true : undefined}
        className={`${TRACE_HOST} grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2${box}${wide}`}
        key={key}
      >
        {chart ?? (
          <>
            <Heading className="font-display text-h4 first-letter:uppercase">{title}</Heading>
            {actions}
            {limits && loading ? (
              <p role="status" className="text-small text-text-secondary">
                Loading the portfolio limits.
              </p>
            ) : limits && failed ? (
              <>
                <p role="note" className="text-small text-text-secondary">
                  The portfolio basis could not be loaded.
                </p>
                {!print && <ChartTable caption={title} {...chartTable(table)} />}
              </>
            ) : (
              <>
                <GapPanel
                  role="note"
                  reason={
                    limits
                      ? "The portfolio limits could not be checked against the mandate for this run."
                      : refusal
                  }
                />
                {!print && <ChartTable caption={title} {...chartTable(table)} />}
              </>
            )}
          </>
        )}
        {!print && qualified.has(descriptor) && (
          <ChartQualifications
            category={category}
            sections={sourceSections}
            line={line}
            evidenceHref={evidenceHref}
          />
        )}
      </div>
    ));
  });
  // At lg the cards sit two to a row: the primary card, and a card left alone in its row, take both.
  const wides = widths(entries.map((e) => e.first));
  const views = entries.map(({ draw }, at) => draw(cards && wides[at] ? " lg:col-span-2" : ""));
  return views.length === 0 ? null : (
    <div
      className={`grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4${cards ? " lg:grid-cols-2" : ""}`}
    >
      {views}
    </div>
  );
}

/** Limits-only entry point kept free of Recharts and forecast chart bundles. */
export function PortfolioLimitsVisual(props: LegacyVisualsProps) {
  return <LegacyVisualsBase {...props} />;
}
