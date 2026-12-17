import type { ReactNode } from "react";
import { MissingValue } from "@/components/gap/MissingValue";
import { cx } from "@/utils/cx";
import { moduleName } from "../../api";
import { FindingParagraph, findingBlocks, readFinding } from "../../ReportContent";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { edgeMap } from "../../visuals/EdgeMap";
import { namedTable, traceKey } from "../../reportView";
import { figureSource, moduleSource } from "../overview/figureData";
import { figureShown, lastTwo, periodSeries, type Point, type Series } from "../overview/read";
import { Bento, Figure } from "../overview/Tile";
import { Bullets, leadTests } from "./bullet";
import { withDraws } from "./draws";
import {
  Beside,
  CompactGap,
  GapCell,
  LeadFigure,
  LeadGap,
  LeadTile,
  MapTile,
  Notes,
  Trace,
  edgeTable,
  statedGap,
} from "./parts";
import {
  CELL_IN_EVIDENCE,
  uniqueColumnOf,
  leadHref,
  mapOf,
  readerCell,
  registerTable,
  drawsNothing,
  sectionParagraphs,
  statedInProse,
  type MapRead,
} from "./read";
import { slotSections } from "./foundation/financialSlots";
import { PublishedSource } from "../PublishedTrace";
import { hasRiskScores, RiskScoreGauges, riskScoreSectionLines } from "../RiskScoreGauges";
import type { LeadProps, ModuleSlot } from "./types";

const LEDGER_HEADER = [
  "direction",
  "rank",
  "label",
  "mechanism",
  "evidence_ids",
  "status",
  "source_id",
  "source_locator",
  "as_of",
].join("|");

type Item = {
  rank: number;
  label: string;
  mechanism: string;
  why?: string;
  effect?: string;
  /** The line the effect was read from, when it is another row than this one. */
  effectLine?: number;
  figure?: string;
  /** The driver's name as written, for matching one row to another; empty when none is written. */
  name: string;
  line: number;
};
/**
 * `unplaced`: rows whose direction is neither side, as "<label> (<direction as written>)"; `words`:
 * each side's heading in the module's own word for it, as first written; `table`: the rows read,
 * with the columns a reader may see; `oneSequence`: ranks run once across both sides, not per side.
 */
type Ledger = {
  strengths: Item[];
  weaknesses: Item[];
  unplaced: string[];
  words: { strengths: string; weaknesses: string };
  table: Table;
  oneSequence: boolean;
};

type Table = Extract<OutputEntry["sections"][number]["blocks"][number], { type: "table" }>;

const EFFECT_HEADERS = [
  "credit effect",
  "credit_effect",
  "credit implication",
  "credit_implication",
  "credit consequence",
  "credit_consequence",
  "credit impact",
  "credit_impact",
  "effect",
] as const;

const WHY_HEADERS = ["why", "risk mechanic", "risk_mechanic", "mechanic"] as const;

const FILTER_EFFECT_HEADERS = [
  "Credit Implication",
  "Credit implication",
  "credit_implication",
  "Credit Effect",
  "Credit effect",
  "credit_effect",
  "Credit Consequence",
  "Credit consequence",
  "Credit Impact",
  "Effect",
] as const;

const FILTER_WHY_HEADERS = [
  "Risk Mechanic",
  "Risk mechanic",
  "risk_mechanic",
  "Why",
  "Mechanism",
] as const;

function uniqueAliasColumn(table: Table, aliases: readonly string[]): number {
  for (const alias of aliases) {
    const column = uniqueColumnOf(table, alias);
    if (column >= 0) return column;
  }
  return -1;
}

const MECHANISM_EFFECT =
  /^(.*?)(?:^|[.;|\n]\s*)(?:credit\s+(?:effect|implication|consequence|impact))\s*:\s*(.+)$/is;

function splitMechanismEffect(raw: string): { mechanism: string; effect: string } {
  const match = MECHANISM_EFFECT.exec(raw);
  if (!match) return { mechanism: written(raw), effect: "" };
  const effect = written(match[2] ?? "");
  if (!effect) return { mechanism: written(raw), effect: "" };
  const body = written(match[1] ?? "");
  return { mechanism: body, effect };
}

/** The typed table's columns a reader may see; the rest are source identities held in Evidence. */
const TYPED_READER = [
  "direction",
  "rank",
  "label",
  "mechanism",
  "why",
  "credit effect",
  "figure",
  "as_of",
];

function readerColumnFor(table: Table, name: string): number {
  if (name === "why") return uniqueAliasColumn(table, WHY_HEADERS);
  if (name === "credit effect") return uniqueAliasColumn(table, EFFECT_HEADERS);
  return uniqueColumnOf(table, name);
}

function readerColumns(table: Table, names: readonly string[]): Table {
  const kept = names.map((name) => readerColumnFor(table, name)).filter((column) => column >= 0);
  return {
    ...table,
    // A column key ("as_of") drawn as words ("As of").
    headers: kept.map((column) =>
      (table.headers[column] ?? "")
        .replaceAll("_", " ")
        .replace(/^./, (first) => first.toUpperCase()),
    ),
    rows: table.rows.map(({ cells, line }) => ({
      line,
      cells: kept.map((column) => cells[column] ?? ""),
    })),
  };
}

/** Driver name normalized for typography/punctuation matching without collapsing distinct phrases. */
const nameOf = (text: string) => {
  const name = text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replaceAll("**", "")
    .replaceAll("__", "")
    .replaceAll("*", "")
    .replaceAll("`", "")
    .replace(/[\u2012\u2013\u2014\u2015\u2212]/g, "-")
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/^(?:#?\d+[.:)]\s+|[sw]\d+\s*[-:]\s*)/i, "")
    .replace(/\s+/g, " ")
    .replace(/[.:;]+$/, "")
    .trim()
    .toLowerCase();
  return name === "—" || name === "-" ? "" : name;
};

const byRank = (a: Item, b: Item) => a.rank - b.rank;
const rankOf = (text: string) =>
  /^\d+$/.test(text.trim()) ? Number(text) : Number.POSITIVE_INFINITY;
const presentText = (text?: string) => text?.trim().replace(/^[–—-]$/, "") ?? "";
/** A ledger cell as written; one whose every word names a source reads "In Evidence" (the row's trace). */
const written = (text: string) => presentText(readerCell(text));
/** A ledger label as written; one naming a source is in Evidence, a missing one not stated. */
const labelOf = (text: string) => {
  const cell = readerCell(text);
  return cell === "" || cell === "—" || cell === "-" ? "Not stated" : cell;
};

type Sides = Readonly<Record<string, "strengths" | "weaknesses">>;

/** Files an item by the side its direction names, or as not placed with the direction as written. */
function place(ledger: Ledger, sides: Sides, direction: string, item: Item) {
  const key = direction.trim();
  const side = Object.hasOwn(sides, key.toLowerCase()) ? sides[key.toLowerCase()] : undefined;
  if (side && !ledger[side].length) ledger.words[side] = readerCell(key);
  if (side) ledger[side].push(item);
  else ledger.unplaced.push(`${item.label} (${readerCell(key) || "no direction stated"})`);
}

/** The typed strengths and weaknesses table, wherever the module put it. */
function typedLedger(entry: LeadProps["entry"]): Ledger | null {
  const required = LEDGER_HEADER.split("|");
  const fullMatches = entry.sections.flatMap(({ blocks }) =>
    blocks.filter(
      (block) =>
        block.type === "table" && required.every((header) => uniqueColumnOf(block, header) >= 0),
    ),
  );
  const slimMatches = fullMatches.length
    ? []
    : entry.sections.flatMap(({ blocks }) =>
        blocks.filter(
          (block) =>
            block.type === "table" &&
            ["direction", "rank", "label"].every((header) => uniqueColumnOf(block, header) >= 0) &&
            (uniqueColumnOf(block, "mechanism") >= 0 ||
              uniqueAliasColumn(block, WHY_HEADERS) >= 0) &&
            uniqueAliasColumn(block, EFFECT_HEADERS) >= 0,
        ),
      );
  const matches = fullMatches.length ? fullMatches : slimMatches;
  const [found] = matches;
  if (matches.length !== 1 || found?.type !== "table") return null;
  const columns = {
    direction: uniqueColumnOf(found, "direction"),
    rank: uniqueColumnOf(found, "rank"),
    label: uniqueColumnOf(found, "label"),
    mechanism: uniqueColumnOf(found, "mechanism"),
    why: uniqueAliasColumn(found, WHY_HEADERS),
    effect: uniqueAliasColumn(found, EFFECT_HEADERS),
    figure: uniqueColumnOf(found, "figure"),
  };
  const ledger: Ledger = {
    strengths: [],
    weaknesses: [],
    unplaced: [],
    words: { strengths: "STRENGTH", weaknesses: "WEAKNESS" },
    table: readerColumns(found, TYPED_READER),
    oneSequence: false,
  };
  const sides = { strength: "strengths", weakness: "weaknesses" } as const;
  for (const { cells, line } of found.rows) {
    const rawMechanism = cells[columns.mechanism] ?? "";
    const explicitEffect = written(cells[columns.effect] ?? "");
    const parsed = explicitEffect
      ? { mechanism: written(rawMechanism), effect: explicitEffect }
      : splitMechanismEffect(rawMechanism);
    const item: Item = {
      rank: rankOf(cells[columns.rank] ?? ""),
      label: labelOf(cells[columns.label] ?? ""),
      name: nameOf(cells[columns.label] ?? ""),
      mechanism: parsed.mechanism,
      why: written(cells[columns.why] ?? ""),
      effect: parsed.effect,
      figure: written(cells[columns.figure] ?? "").replace(/^In Evidence$/, ""),
      line,
    };
    place(ledger, sides, cells[columns.direction] ?? "", item);
  }
  return ledger;
}

/** The materiality filter split by its Direction column. */
function filterLedger(entry: LeadProps["entry"]): Ledger | null {
  const found = registerTable(entry, "T2.10", ["Rank", "Driver", "Direction"]);
  if (!found) return null;
  const at = {
    rank: uniqueColumnOf(found, "Rank"),
    driver: uniqueColumnOf(found, "Driver"),
    direction: uniqueColumnOf(found, "Direction"),
    mechanic: uniqueAliasColumn(found, FILTER_WHY_HEADERS),
    implication: uniqueAliasColumn(found, FILTER_EFFECT_HEADERS),
  };
  if (at.rank < 0 || at.driver < 0 || at.direction < 0) return null;
  const ledger: Ledger = {
    strengths: [],
    weaknesses: [],
    unplaced: [],
    words: { strengths: "Positive", weaknesses: "Negative" },
    table: found,
    oneSequence: true,
  };
  const sides = { positive: "strengths", negative: "weaknesses" } as const;
  for (const { cells, line } of found.rows) {
    const item = {
      rank: rankOf(cells[at.rank] ?? ""),
      label: labelOf(cells[at.driver] ?? ""),
      name: nameOf(cells[at.driver] ?? ""),
      why: written(cells[at.mechanic] ?? ""),
      effect: written(cells[at.implication] ?? ""),
      mechanism: [at.mechanic, at.implication]
        .map((column) => (column < 0 ? "" : written(cells[column] ?? "")))
        .filter(Boolean)
        .join(" "),
      line,
    };
    place(ledger, sides, cells[at.direction] ?? "", item);
  }
  return ledger;
}

function Column({
  title,
  items,
  href,
}: {
  title: string;
  items: Item[];
  href: (line?: number) => string;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <h4 className="text-small font-medium text-text-primary">{title}</h4>
      {items.length ? (
        <ol aria-label={title} className="flex flex-col">
          {[...items].sort(byRank).map((item) => (
            <li
              key={item.line}
              className="flex items-start justify-between gap-3 border-t border-border-hairline py-2.5 first:border-t-0"
            >
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-small font-medium wrap-anywhere text-text-primary">
                  {item.label}
                </span>
                {(item.why || item.mechanism) && (
                  <span
                    className={cx(
                      "text-small wrap-anywhere",
                      (item.why || item.mechanism) === CELL_IN_EVIDENCE
                        ? "text-gap-text"
                        : "text-text-secondary",
                    )}
                  >
                    {item.why || item.mechanism}
                  </span>
                )}
              </span>
              <Trace href={href(item.line)} name={item.label} />
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-small text-gap-text">None listed.</p>
      )}
    </div>
  );
}

const LEDGER = "Strengths and weaknesses";

/**
 * A typed row that states no credit effect takes the materiality filter's own, only where one typed
 * row and one filter row on the same side write the same driver name. Anything looser stays a gap.
 */
function withFilterEffects(typed: Ledger, filter: Ledger | null): Ledger {
  if (!filter) return typed;
  const side = (key: "strengths" | "weaknesses") =>
    typed[key].map((item) => {
      if (presentText(item.effect) || !item.name) return item;
      const same = (other: Item) => other.name === item.name;
      const [match, ...more] = filter[key].filter(same);
      const effect = presentText(match?.effect);
      if (!match || !effect || more.length || typed[key].filter(same).length > 1) return item;
      return { ...item, effect, effectLine: match.line };
    });
  return { ...typed, strengths: side("strengths"), weaknesses: side("weaknesses") };
}

/** The ledger the page draws: the typed table, or the materiality filter, or none. */
function ledgerOf(entry: LeadProps["entry"]) {
  const filter = filterLedger(entry);
  const typed = typedLedger(entry);
  return typed ? withFilterEffects(typed, filter) : filter;
}

/** The ranked ledger's title when the module also wrote a passage under the plain one. */
const RANKED = "Ranked strengths and weaknesses";

function LedgerTile({
  ledger,
  href,
  alongside,
}: {
  ledger: ReturnType<typeof ledgerOf>;
  href: (line?: number) => string;
  /** The module wrote its own "Strengths and weaknesses" passage, which the frame draws under that title. */
  alongside: boolean;
}) {
  if (!ledger)
    return (
      <LeadGap
        span={12}
        label={LEDGER}
        title={LEDGER}
        reason="This page could not read a ranked list of strengths and weaknesses."
      />
    );
  return (
    <LeadTile
      span={8}
      label={alongside ? RANKED : LEDGER}
      title={alongside ? RANKED : LEDGER}
      className="cs-mod-card w-full self-start"
    >
      <div className="cs-lead-polarity grid min-w-0 grid-cols-1 gap-6 md:grid-cols-2">
        <Column title={ledger.words.strengths} items={ledger.strengths} href={href} />
        <Column title={ledger.words.weaknesses} items={ledger.weaknesses} href={href} />
      </div>
      <Notes notes={ledger.unplaced.map((text) => `Not placed: ${text}`)} />
    </LeadTile>
  );
}

function Stat({ name, trace, children }: { name: string; trace?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 border-t border-border-hairline pt-3 first:border-t-0 first:pt-0">
      <dt className="flex items-start justify-between gap-2 text-caption text-text-tertiary">
        {name}
        {trace}
      </dt>
      <dd className="flex min-w-0 flex-col gap-1">{children}</dd>
    </div>
  );
}

/** The three measures side by side from lg, divided by hairlines; one under another below it. */
const STRIP =
  "grid min-w-0 grid-cols-1 gap-x-6 gap-y-3 lg:grid-cols-3 lg:[&>div]:border-t-0 lg:[&>div]:pt-0 lg:[&>div:not(:first-child)]:border-l lg:[&>div:not(:first-child)]:pl-6";

const Reason = ({ children }: { children: ReactNode }) => (
  <span className="text-small text-gap-text">{children}</span>
);

const Caption = ({ children }: { children: ReactNode }) => (
  <span className="text-caption wrap-anywhere text-text-secondary">{children}</span>
);

/** A row's own "Basis and limitation" cell in a chart table, as a working page shows it. */
function basisAt(entry: OutputEntry, chart: string, line: number | undefined) {
  const table = namedTable(entry, `Chart data: ${chart}`, ["Period", "Reporting unit"]);
  const column = table ? uniqueColumnOf(table, "Basis and limitation") : -1;
  const row = table?.rows.find((item) => item.line === line);
  return column < 0 || !row ? "" : readerCell(row.cells[column] ?? "");
}

const FINANCIALS = moduleName("CP-1");
const COVENANTS = moduleName("CP-4");

/**
 * The module entry a stat reads, or why there is none: as the Overview reads it, but an unreadable
 * handoff in the page's own words (the frame and Evidence hold the store's reason).
 */
function sourceEntry(view: LeadProps["view"], module: string, name: string, owner: string) {
  const read = moduleSource(view, module, name);
  return read.entry?.output.parseError
    ? { entry: read.entry, reason: `${owner}'s output could not be read; it is in Evidence.` }
    : read;
}

/** Each stated figure of a series with its period, when no period can be called the latest. */
function ByPeriod({ name, series }: { name: string; series: Series }) {
  return (
    <ul aria-label={`${name} by period`} className="flex flex-col gap-1">
      {series.points.map((point) => {
        const figure = figureShown(point, series.unit);
        const gap = figure === null ? statedGap(readerCell(point.cell)) : null;
        return (
          <li key={point.line} className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-caption text-text-tertiary">
              {point.period || "Period not stated"}
            </span>
            {figure !== null ? (
              <Figure className="text-small">{figure}</Figure>
            ) : gap ? (
              <GapCell word={gap.word} reason={gap.reason} />
            ) : (
              <GapCell word={readerCell(point.cell) || "Not stated"} />
            )}
          </li>
        );
      })}
    </ul>
  );
}

function seriesCaption(point: Point, unit: string) {
  const figure = figureShown(point, unit);
  if (figure !== null) return figure;
  const plain = point.cell.replaceAll("**", "").replaceAll("`", "").trim();
  const [, status, detail] = /^(Not(?: [a-z]+)+):\s*(\S.*)$/i.exec(plain) ?? [];
  if (status && detail) {
    const reason = readerCell(detail);
    return reason ? `${status}: ${reason}` : status;
  }
  return readerCell(point.cell) || "Not stated";
}

/**
 * One measure of the Financial foundation: its latest figure by period with its period, basis cell
 * and owner in words. "from <prior>" and no change or bar, only for the period a year earlier
 * by the handoff's period table, on the same basis; otherwise no comparison. When the periods cannot
 * be ordered, each stated figure with its period and no latest.
 */
function SeriesStat({
  props,
  name,
  chart,
  heading,
  alongside,
}: {
  props: LeadProps;
  name: string;
  chart: string;
  heading: RegExp;
  /** A second column of the same row, drawn beside the figure: the row's note may speak of it. */
  alongside?: { name: string; heading: RegExp };
}) {
  const { entry, reason } = sourceEntry(props.view, "CP-1", "The financial foundation", FINANCIALS);
  const series = entry && !reason ? periodSeries(entry, chart, heading) : null;
  if (!entry || reason || !series)
    return (
      <Stat name={name}>
        <Reason>{reason ?? `This page could not read ${name} from ${FINANCIALS}.`}</Reason>
      </Stat>
    );
  const { latest, prior } = lastTwo(series, entry);
  if (!latest)
    return series.points.length ? (
      <Stat
        name={name}
        trace={<Trace href={evidencePath(props.run.folder, entry, series.line)} name={name} />}
      >
        <Caption>{FINANCIALS}</Caption>
        <ByPeriod name={name} series={series} />
      </Stat>
    ) : (
      <Stat name={name}>
        <Reason>{`This page could not read ${name} from ${FINANCIALS}.`}</Reason>
      </Stat>
    );
  const shown = (point: Point) => figureShown(point, series.unit) ?? point.cell;
  const basis = basisAt(entry, chart, latest.line);
  const other = alongside ? periodSeries(entry, chart, alongside.heading) : null;
  const beside = other?.points.find((point) => point.line === latest.line);
  const gap = latest.value === null ? statedGap(readerCell(latest.cell)) : null;
  const before =
    prior &&
    prior.value !== null &&
    latest.value !== null &&
    basisAt(entry, chart, prior.line) === basis
      ? { prior }
      : null;
  return (
    <Stat
      name={name}
      trace={<Trace href={evidencePath(props.run.folder, entry, latest.line)} name={name} />}
    >
      <Caption>{`${latest.period}, ${FINANCIALS}`}</Caption>
      {latest.value !== null ? (
        <Figure className="text-h3 font-medium">{shown(latest)}</Figure>
      ) : gap ? (
        <GapCell word={gap.word} reason={gap.reason} />
      ) : (
        <GapCell word={readerCell(latest.cell) || "Not stated"} />
      )}
      {alongside && beside && (
        <Caption>{`${alongside.name} ${seriesCaption(beside, other?.unit ?? "")}`}</Caption>
      )}
      {basis && <Caption>{basis}</Caption>}
      {before && <Caption>{`from ${shown(before.prior)} in ${before.prior.period}`}</Caption>}
    </Stat>
  );
}

/**
 * The covenant module's own first test: its current and threshold labelled on the shared bullet, its
 * stated gap when it is one, with the owner and the row's basis in words. No other module's measure.
 */
function HeadroomStat({ props }: { props: LeadProps }) {
  const name = "Covenant headroom";
  const source = figureSource(props.view, "CP-4", name, COVENANTS);
  const { reason } = sourceEntry(props.view, "CP-4", COVENANTS, COVENANTS);
  if (source.state === "gap")
    return (
      <Stat name={name}>
        <Reason>{reason ?? `This page could not read covenant headroom from ${COVENANTS}.`}</Reason>
      </Stat>
    );
  const first = leadTests(source.table, source.descriptor)?.[0];
  if (!first)
    return (
      <Stat name={name}>
        <Reason>{`This page could not read a covenant test from ${COVENANTS}.`}</Reason>
      </Stat>
    );
  const column = source.table.headers.findIndex((header) => /^Basis and limitation$/i.test(header));
  const basis = column < 0 ? "" : readerCell(source.table.rows[0]?.[column] ?? "");
  const line = source.table.rowLines?.[0] ?? source.table.line;
  return (
    <Stat
      name={name}
      trace={<Trace href={evidencePath(props.run.folder, source.entry, line)} name={name} />}
    >
      <Caption>{COVENANTS}</Caption>
      <Bullets label={name} tests={[first]} tone="neutral" />
      {/* The bullet already prints the first test's own condition; the caption is for a shared basis. */}
      {basis && basis !== first.condition && <Caption>{basis}</Caption>}
    </Stat>
  );
}

/** CP-2: the credit view in one place: what supports it, what weakens it, and how risk travels. */
export const CreditLead = withDraws(
  function CreditLead(props: LeadProps) {
    const { entry } = props;
    if (drawsNothing(entry)) return null;
    const href = leadHref(props);
    const read = ledgerOf(entry);
    // A written ledger passage is the frame's; the lead adds no gap of the same title above it.
    const written = !read && sectionParagraphs(entry, LEDGER).length > 0;
    const measures = (strip: boolean) => (
      <LeadTile
        span={strip ? 12 : 4}
        label="Leverage, cover and headroom"
        title="Leverage, cover and headroom"
        className="w-full self-start"
      >
        <dl className={strip ? STRIP : "flex flex-col gap-3"}>
          <SeriesStat
            props={props}
            name="Total debt / EBITDA"
            chart="leverage"
            heading={/^Total debt \/ EBITDA$/}
            alongside={{ name: "Net debt / EBITDA", heading: /^Net debt \/ EBITDA$/ }}
          />
          <SeriesStat
            props={props}
            name="EBITDA / cash interest"
            chart="interest cover"
            heading={/^EBITDA \/ cash interest$/}
          />
          <HeadroomStat props={props} />
        </dl>
      </LeadTile>
    );
    const transmission = mapOf(entry, "credit-risk transmission");
    const longMap = "edges" in transmission && transmission.edges.length > 3;
    const map = (span: 4 | 12) =>
      !statedInProse(entry, "Map: credit-risk transmission") && (
        <MapTile
          map={mapOf(entry, "credit-risk transmission")}
          href={href}
          span={span}
          label="Credit-risk transmission"
          title="Credit-risk transmission"
          absent="This page could not read the credit-risk transmission."
        />
      );
    // The ledger heads the page with the measures and the map stacked beside it. With no ledger
    // the measures are one strip across the row and the map takes the next: three stacked figures
    // in a third of the row stood far taller than the map beside them.
    return (
      <Bento>
        {!written && (
          <LedgerTile
            ledger={read}
            href={href}
            alongside={sectionParagraphs(entry, LEDGER).length > 0}
          />
        )}
        {read && longMap ? (
          // A map of several edges is a long flow: beside the ledger it ran far below it and left
          // the ledger's side of the row empty. It takes its own row.
          <>
            <Beside>{measures(false)}</Beside>
            {map(12)}
          </>
        ) : read ? (
          <Beside>
            {measures(false)}
            {map(4)}
          </Beside>
        ) : (
          <>
            {measures(true)}
            {map(12)}
          </>
        )}
      </Bento>
    );
  },
  ["maps"],
);

const RANKS = [1, 2, 3] as const;
const TRANSMISSION = "Credit-risk transmission";
const OUTLOOK = "Outlook";

/** One of a side's three places: the row drawn there, or why none is. */
type Place = { rank?: number; item?: Item; reason: string };

const ABSENT = "not in this run";

/** A side whose ranks run from 1 on their own: each place is the one row written at its rank. */
function sidePlaces(items: readonly Item[]): Place[] {
  return RANKS.map((rank) => {
    const [item, ...more] = items.filter((other) => other.rank === rank);
    return more.length
      ? { rank, reason: "More than one row is written at this rank; they are in Records." }
      : { rank, item, reason: ABSENT };
  });
}

/**
 * A side of one sequence shared with the other side: its first three rows in rank order, each under
 * its written rank. A row with no rank, or one repeated on the side, takes no place.
 */
function sequencePlaces(items: readonly Item[]): Place[] {
  const ranked = items
    .filter(
      (item) =>
        Number.isFinite(item.rank) && items.filter(({ rank }) => rank === item.rank).length === 1,
    )
    .sort(byRank);
  const reason =
    ranked.length < items.length
      ? "Rows on this side without one rank of their own are in Records."
      : ABSENT;
  return RANKS.map((_, at) => {
    const item = ranked[at];
    return { rank: item?.rank, item, reason };
  });
}

function GapOr({ text, subject, href }: { text?: string; subject: string; href: string }) {
  return text || <MissingValue subject={subject} reason={ABSENT} evidenceHref={href} />;
}

function RankedColumn({
  title,
  places,
  weakness = false,
  showEffects,
  href,
}: {
  title: string;
  places: readonly Place[];
  weakness?: boolean;
  showEffects: boolean;
  href: ReturnType<typeof leadHref>;
}) {
  return (
    <div className="grid content-start gap-2 md:row-span-4 md:[grid-template-rows:subgrid]">
      <h4 className="font-medium text-text-primary">{title}</h4>
      <ol aria-label={title} className="grid gap-2 md:row-span-3 md:[grid-template-rows:subgrid]">
        {places.map(({ rank, item, reason }, at) => {
          const name = `${title}, ${rank === undefined ? "place" : "rank"} ${String(rank ?? at + 1)}`;
          return (
            <li
              data-trace-item
              key={item?.line ?? `empty-${String(at)}`}
              className="grid min-w-0 content-start gap-2 rounded-ds-sm border border-border-hairline p-3"
            >
              <div className="flex min-w-0 items-start justify-between gap-2">
                <div className="flex min-w-0 gap-2 text-small">
                  {rank !== undefined && (
                    <span
                      className={cx(
                        "h-fit shrink-0 rounded-ds-xs px-1.5 font-mono font-medium text-text-primary",
                        weakness ? "bg-pastel-red-fill" : "bg-pastel-blue-fill",
                      )}
                    >
                      #{rank}
                    </span>
                  )}
                  <span className="font-medium text-text-primary">{item?.label ?? "–"}</span>
                </div>
                {item ? (
                  !item.figure && <Trace href={href(item.line)} name={item.label} />
                ) : (
                  <PublishedSource
                    href={href()}
                    name={name}
                    context={{
                      heading: name,
                      statement: "",
                      details: [],
                      notes: { gaps: [reason] },
                    }}
                  >
                    Source
                  </PublishedSource>
                )}
              </div>
              {item ? (
                <>
                  <dl className="grid min-w-0 gap-y-1 text-small">
                    <dt className="font-medium text-text-small-strong">Why</dt>
                    <dd className="wrap-anywhere text-text-primary">
                      <GapOr
                        text={item.why || item.mechanism}
                        subject={`${item.label}, why`}
                        href={href(item.line)}
                      />
                    </dd>
                    {showEffects && (
                      <>
                        <dt className="mt-1 font-medium text-text-small-strong">Credit effect</dt>
                        <dd className="flex flex-wrap items-center gap-2 wrap-anywhere text-text-primary">
                          <GapOr
                            text={presentText(item.effect)}
                            subject={`${item.label}, credit effect`}
                            href={href(item.line)}
                          />
                          {item.effectLine !== undefined && (
                            <Trace
                              href={href(item.effectLine)}
                              name={`${item.label}: credit effect`}
                            />
                          )}
                        </dd>
                      </>
                    )}
                  </dl>
                  {item.figure && (
                    <a
                      href={href(item.line)}
                      aria-label={`Source for ${item.label}: ${item.figure}`}
                      className="w-fit rounded-ds-sm border border-border-control px-2 py-1 font-mono text-caption text-text-link outline-focus-ring hover:bg-action-subtle focus-visible:outline-2"
                    >
                      {item.figure}
                    </a>
                  )}
                </>
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

type WrittenBlock = Extract<OutputEntry["sections"][number]["blocks"][number], { type: "text" }>;

function CreditPassage({
  lead,
  block,
  heading,
}: {
  lead: LeadProps;
  block: WrittenBlock;
  heading: string;
}) {
  return (
    <FindingParagraph
      block={block}
      trace={traceKey(lead.entry, block.line)}
      href={evidencePath(lead.run.folder, lead.entry, block.line)}
      pathway={lead.run.pathway}
      disclosure={heading}
    />
  );
}

function rankedSlot(lead: LeadProps) {
  const ledger = ledgerOf(lead.entry);
  const placesOf = ledger?.oneSequence ? sequencePlaces : sidePlaces;
  const strengths = placesOf(ledger?.strengths ?? []);
  const weaknesses = placesOf(ledger?.weaknesses ?? []);
  const places = [...strengths, ...weaknesses];
  const showEffects = places.some(({ item }) => Boolean(presentText(item?.effect)));
  const selected = places.flatMap(({ item }) => item?.line ?? []);
  const hasRanks = selected.length > 0;
  const unshown = ledger?.table.rows.filter(({ line }) => !selected.includes(line)) ?? [];
  const fallback = hasRanks
    ? []
    : findingBlocks(lead.entry.sections, lead.entry)
        .filter(({ heading }) => heading === LEDGER)
        .flatMap(({ blocks }) => blocks.filter((block) => block.type === "text"));
  const scoreLines = hasRiskScores(lead.entry) ? riskScoreSectionLines(lead.entry) : [];
  if (!hasRanks && !fallback.length && !unshown.length && !scoreLines.length) return null;
  const href = leadHref(lead);
  return {
    sectionLines: [
      ...slotSections(lead.entry, [...selected, ...fallback.map(({ line }) => line)]),
      ...scoreLines,
    ],
    indicator: hasRanks ? undefined : ("gap" as const),
    unshownRows: ledger && unshown.length ? [{ ...ledger.table, rows: unshown }] : undefined,
    content: (
      <div className="grid gap-4">
        {hasRanks && (
          <div className="grid min-w-0 gap-x-4 gap-y-2 md:grid-cols-2">
            <RankedColumn
              title="Strengths"
              places={strengths}
              showEffects={showEffects}
              href={href}
            />
            <RankedColumn
              title="Weaknesses"
              places={weaknesses}
              showEffects={showEffects}
              href={href}
              weakness
            />
          </div>
        )}
        {fallback.map((block) => (
          <CreditPassage key={block.line} lead={lead} block={block} heading="Unranked findings" />
        ))}
        {!hasRanks && ledger && unshown.length > 0 && (
          <div data-trace-item className="flex min-w-0 flex-wrap items-center gap-2">
            <CompactGap>This page could not place the written findings in the ranking.</CompactGap>
            <Trace href={href(ledger.table.line)} name="Ranked findings" written />
          </div>
        )}
        {scoreLines.length > 0 && (
          <section
            aria-label="Risk score gauges"
            className="grid gap-3 border-t border-border-hairline pt-4"
          >
            <h4 className="text-small font-medium text-text-primary">Risk score gauges</h4>
            <RiskScoreGauges lead={lead} />
          </section>
        )}
      </div>
    ),
  };
}

/** How a paragraph may open its range: "Over the next", "Over", "Within the coming". */
const OVER = String.raw`(?:over|across|within|during|in|for)\s+(?:the\s+)?(?:(?:next|coming)\s+)?`;
const TO = String.raw`\s*(?:[–—-]|\bto\b)\s*`;

/**
 * The openings that place a paragraph in a horizon (REF_CP-2 step 08: "Short-term outlook: 12-24
 * months. Medium-term outlook: 3-5 years."): the horizon's range or its name. Nothing else places
 * one; an unplaced paragraph is drawn beneath the horizons.
 */
function opening(from: string, to: string, unit: string, term: string) {
  const range = `${from}(?:\\s*${unit})?${TO}${to}\\s*${unit}\\b`;
  return new RegExp(
    [
      `^(?:${OVER}${range}`,
      `${range}\\s*:`,
      String.raw`(?:in|over)\s+the\s+${term}[- ]term\b`,
      String.raw`(?:the\s+)?${term}[- ]term\s+outlook\b`,
      String.raw`${term}[- ]term\s*(?:\([^)]*\)\s*)?:)`,
    ].join("|"),
    "i",
  );
}

const HORIZONS = [
  {
    label: "12–24m",
    heading: /^(?:12[–-]24m|(?:near|short)[- ]term outlook)$/i,
    paragraph: opening("(?:12|twelve)", "(?:24|twenty[- ]four)", "months", "(?:near|short)"),
  },
  {
    label: "3–5y",
    heading: /^(?:3[–-]5y|medium[- ]term outlook)$/i,
    paragraph: opening("(?:3|three)", "(?:5|five)", "years", "medium"),
  },
  {
    label: "Downside",
    heading:
      /^(?:(?:qualitative\s+)?downside(?:\s*\/\s*stress)?(?:\s+(?:scenario|case|path|triggers?|risks?))?|stress\s+scenario)$/i,
    paragraph:
      /^(?:(?:a|the|one)\s+(?:realistic|primary|main|key|severe|stress|qualitative)?\s*(?:downside|stress)(?:\s+(?:scenario|case|path|triggers?|risk))?\b|(?:qualitative\s+)?downside(?:\s+(?:scenario|case|path|triggers?|risks?))?\s*[:—–-]|(?:under|in)\s+(?:a|the)\s+(?:realistic\s+)?(?:downside|stress)\b|downside\s+(?:begins|starts|would|could|comes|arises|centers|centres|transmits)\b)/i,
  },
  {
    label: "Management levers",
    heading:
      /^(?:management\s+(?:levers?|actions?|responses?|mitigants?|mitigation|options)(?:\s+and\s+\w+)?|levers\s+available\s+to\s+management)$/i,
    paragraph:
      /^(?:management\s+(?:levers?|actions?|responses?|mitigants?|options|tools|could|can|may|would|might)\b|management\s+(?:has|retains)\s+(?:(?:ample|meaningful|substantial|some|additional|several|limited|sufficient)\s+)?(?:flexibility|room|capacity|scope|options?|levers?|mitigants?|discretion\s+to\s+(?:cut|pause|defer|halt|reduce|suspend|preserve|limit|delay|trim|curtail))\b|(?:available|potential|possible|key|primary|realistic)?\s*management\s+(?:levers?|actions?|responses?|mitigants?|options)\b|levers\s+(?:available\s+to\s+management|include)\b|(?:to\s+(?:preserve|protect|mitigate|offset|address)\b[^.]*,\s*)?management\s+(?:could|can|may|would|might)\b)/i,
  },
] as const;

/** A section holding several horizons' paragraphs: the module's own, or step 08's name. */
const OUTLOOK_SECTION =
  /^Outlook(?:(?:\s*[,/&-]|\s+(?:and|&))\s*(?:qualitative\s+downside|stress\s+scenario|tailwinds|headwinds|management\s+levers))*$/i;

const cleanOpening = (text: string) =>
  readFinding(text)
    .body.replace(/^\s*(?:[-*•]+|\d+\.)\s+/, "")
    .replace(/^[*_]+/, "");

function outlookSlot(lead: LeadProps) {
  const sections = findingBlocks(lead.entry.sections, lead.entry);
  const buckets = new Map<string, WrittenBlock[]>(HORIZONS.map(({ label }) => [label, []]));
  const others: WrittenBlock[] = [];
  for (const section of sections) {
    const isOutlook = OUTLOOK_SECTION.test(section.heading);
    const headingHorizon = HORIZONS.find(({ heading }) => heading.test(section.heading));
    if (!isOutlook && !headingHorizon) continue;
    for (const block of section.blocks) {
      if (block.type !== "text") continue;
      const openingText = cleanOpening(block.text);
      const target =
        HORIZONS.find(({ paragraph }) => paragraph.test(openingText)) ?? headingHorizon;
      if (target) buckets.get(target.label)?.push(block);
      else if (isOutlook) others.push(block);
    }
  }
  const horizons = HORIZONS.map(({ label }) => ({ label, blocks: buckets.get(label) ?? [] }));
  const placed = horizons.flatMap(({ blocks }) => blocks.map(({ line }) => line));
  const hasHorizons = placed.length > 0;
  if (!hasHorizons && !others.length) return null;
  return {
    sectionLines: slotSections(lead.entry, [...placed, ...others.map(({ line }) => line)]),
    indicator: hasHorizons ? undefined : ("gap" as const),
    content: (
      <div className="grid min-w-0 gap-3 md:grid-cols-2">
        {hasHorizons &&
          horizons.map(({ label, blocks }) => (
            <section
              key={label}
              aria-label={label}
              className="grid min-w-0 content-start gap-2 rounded-ds-sm border border-border-subtle p-3"
            >
              <h4 className="text-small font-medium text-text-primary">{label}</h4>
              {blocks.length ? (
                blocks.map((block) => (
                  <CreditPassage
                    key={block.line}
                    lead={lead}
                    block={block}
                    heading="Read the outlook"
                  />
                ))
              ) : (
                <MissingValue
                  subject={label}
                  reason="not in this run"
                  evidenceHref={leadHref(lead)()}
                />
              )}
            </section>
          ))}
        {others.length > 0 && (
          <div className="grid min-w-0 gap-2 md:col-span-2">
            {others.map((block) => (
              <CreditPassage
                key={block.line}
                lead={lead}
                block={block}
                heading="Other outlook passages"
              />
            ))}
          </div>
        )}
      </div>
    ),
  };
}

function Transmission({
  map,
  lead,
}: {
  map: Exclude<MapRead, { state: "absent" }>;
  lead: LeadProps;
}) {
  const href = leadHref(lead);
  const graph =
    map.state === "ready" && map.edges.length > 1 && !map.gaps.length
      ? edgeMap({
          line: map.line,
          headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
          rows: map.edges.map(({ from, relationship, type, to }) => [
            from,
            relationship,
            type,
            to,
            "",
          ]),
          evidenceInDrawer: true,
        })
      : null;
  if (graph && map.state === "ready") {
    return (
      <LeadFigure
        span={12}
        label={TRANSMISSION}
        title={TRANSMISSION}
        trace={<Trace href={href(map.line)} name={TRANSMISSION} />}
        figure={graph}
        table={edgeTable(map.edges, href)}
      />
    );
  }
  return (
    <MapTile
      map={map}
      href={href}
      span={12}
      label={TRANSMISSION}
      title={TRANSMISSION}
      absent="not in this run"
      typeColours
    />
  );
}

const creditSlots: readonly ModuleSlot[] = [
  {
    id: "ranked-findings",
    size: "table",
    title: RANKED,
    label: "Ranked findings",
    read: rankedSlot,
  },
  {
    id: "transmission",
    size: "table",
    title: TRANSMISSION,
    label: "Transmission",
    read: (lead) => {
      const map = mapOf(lead.entry, "credit-risk transmission");
      if (map.state === "absent") return null;
      return {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [map.line]),
        indicator: map.state === "gap" ? "gap" : undefined,
        content: <Transmission map={map} lead={lead} />,
      };
    },
  },
  { id: "outlook", size: "prose", title: OUTLOOK, label: OUTLOOK, read: outlookSlot },
];

CreditLead.slots = creditSlots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
