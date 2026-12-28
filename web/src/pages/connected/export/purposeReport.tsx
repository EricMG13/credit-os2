import type { ReactElement } from "react";
import { displayNumber } from "@/utils/displayNumber";
import { ScatterPlot } from "@/components/chart/ScatterPlot";
import { reportDate, scopeLabel } from "../issuerEntry";
import {
  classifySections,
  displayColumns,
  readParagraph,
  readerText,
  runPathway,
  type OutputEntry,
  type PublishedRun,
  type Table,
} from "../publishedReport";
import { PublishedTable } from "../ReportContent";
import { unitCells, unitLabel } from "../moneyUnits";
import { selectedOutput, type SpecialistOverview } from "../report/frontPage";
import {
  PortfolioBasisProvider,
  usePortfolioBasis,
  usePortfolioBasisFailed,
  usePortfolioBasisLoading,
} from "../report/PortfolioBasis";
import { registerTable } from "../report/leads/read";
import { type ReportView } from "../reportView";
import { plainText, richParts } from "../richText";
import { LegacyVisuals } from "../visuals";
import { citesSource, drawnAmount, qualificationBlocks } from "../visuals/drawnQualifications";
import { portfolioLimits } from "../visuals/PortfolioLimits";
import { amount, distinct, rangeTicks } from "../visuals/visualData";
import { printableTable } from "./printTable";
import {
  archivedYieldData,
  chosenPassage,
  covenantLeads,
  distressedLeads,
  earlierScope,
  findingTable,
  legacyEarningsData,
  portfolioDecisionData,
  purposeHeaderMeta,
  readPassages,
  relativeValueData,
  safeTable,
  purposeSectionParagraphs,
  specialistOverview,
  type SafeText,
} from "./purposeReportMeta";

export { specialistOverview };

type Exhibit = { title: string; table: Table; notes: string[] };
/** `withheld` counts the module passages of this section that were read but not printed whole. */
type PurposeSection = { title: string; bodies: string[]; withheld?: number };
/** `withheld` is the same count for the decision's passages that no section below it counts. */
type Purpose = {
  title: string;
  decision: string[];
  withheld?: number;
  restrictions?: string[];
  charts?: ReactElement[];
  gap?: string;
  /** A sentence for each table the report does not show. */
  missing?: string[];
  exhibits?: Exhibit[];
  passages?: PurposeSection[];
  overview?: SpecialistOverview;
};

type PurposeContents = (view: ReportView, run: PublishedRun, safe: SafeText) => Purpose | null;

export function purposeDocument(
  compose: PurposeContents,
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
) {
  const header = purposeHeaderMeta(view, run, safe);
  if (!header) return null;
  const purpose = compose(header.selected, run, safe);
  if (!purpose) return null;
  return {
    issuer: header.issuer,
    ticker: header.ticker,
    date: header.date,
    period: header.period,
    pathway: runPathway(run, view.catalogue),
    scope: scopeLabel(run),
    restrictions: purpose.restrictions ?? [],
    content: <PurposeReport purpose={purpose} pathway={run.pathway} />,
  };
}

function ProseLines({ items }: { items: readonly string[] }) {
  return items.map((body, at) => (
    <p key={`${String(at)}-${body}`}>{richParts(body, readerText)}</p>
  ));
}

function PurposeReport({ purpose, pathway }: { purpose: Purpose; pathway?: string | null }) {
  const { title, decision, withheld = 0, restrictions, charts, passages, exhibits } = purpose;
  const notShown = [...(purpose.gap ? [purpose.gap] : []), ...(purpose.missing ?? [])];
  return (
    <div className="issuer-front-page grid min-w-0 gap-5">
      <section className="issuer-front-page-decision grid gap-2 border-b border-border-hairline pb-4">
        <h2 className="font-display text-h2">{title}</h2>
        {restrictions
          ?.filter((label) => label !== title)
          .map((label, at) => (
            <p key={`${String(at)}-${label}`} className="font-semibold">
              {label}
            </p>
          ))}
        <ProseLines items={decision} />
        {withheld > 0 && <p>{withheldLine(withheld)}</p>}
      </section>
      {charts}
      {notShown.map((sentence) => (
        <p key={sentence}>{sentence}</p>
      ))}
      {exhibits?.map(({ title, table, notes }) => (
        <section key={title} className="grid min-w-0 gap-2">
          <h3 className="font-display text-h4">{title}</h3>
          {notes.map((note, at) => (
            // A table's section can hold the same paragraph twice; each is printed.
            <p key={at}>{richParts(note, readerText)}</p>
          ))}
          <PublishedTable
            table={table}
            heading={title}
            drawCell={unitCells(table)}
            pathway={pathway}
          />
        </section>
      ))}
      {passages?.map(
        ({ title, bodies, withheld = 0 }) =>
          (bodies.length > 0 || withheld > 0) && (
            <section key={title} className="issuer-front-page-passages grid gap-2">
              <h3 className="font-display text-h4">{title}</h3>
              <ProseLines items={bodies} />
              {withheld > 0 && <p>{withheldLine(withheld)}</p>}
            </section>
          ),
      )}
    </div>
  );
}

function withheldLine(count: number) {
  const passages = count === 1 ? "passage in this section is" : "passages in this section are";
  return `${String(count)} ${passages} not shown in this report.`;
}

/** A printed section of every passage under the headings, with the count that was left out. */
function passageSection(
  title: string,
  entry: OutputEntry | undefined,
  headings: readonly string[],
  safe: SafeText,
): PurposeSection {
  if (!entry) return { title, bodies: [] };
  const { passages, withheld } = readPassages(entry, headings, safe);
  return { title, bodies: passages.map(({ body }) => body), withheld };
}

/**
 * A module's one-passage section. The passage is printed here unless it is the report's lead, and
 * the count of the module's candidates that the check left out is printed here either way.
 */
function chosenSection(
  title: string,
  chosen: { body?: string; withheld: number },
  lead: string,
): PurposeSection {
  const { body, withheld } = chosen;
  return { title, bodies: body && body !== lead ? [body] : [], withheld };
}

const CELLS_NOT_SHOWN =
  'This report does not show what the module wrote in the cells of this table that read "Withheld".';

function exhibit(
  table: Table | undefined,
  title: string,
  safe: SafeText,
  note?: string,
  qualifications: readonly string[] = [],
  withhold = false,
): Exhibit[] {
  if (!table?.rows.length || table.headers.some((header) => !safe(header)) || (note && !safe(note)))
    return [];
  const released = qualifications.filter((body) => Boolean(safe(body)));
  const unresolved = withhold || released.length !== qualifications.length;
  const printed = printableTable(table, unresolved);
  const data = printed.table;
  // A column the page does not draw, such as Source, withholds nothing in the columns it does draw.
  const columns = displayColumns(data.headers, false, table.rows);
  if (!columns.length) return [];
  const rows = data.rows.map((row) => {
    if (columns.every((at) => !row.cells[at]?.trim() || safe(row.cells[at]))) return row;
    const cells = row.cells.map((cell, at) =>
      !columns.includes(at) || (at === columns[0] && safe(cell)) ? cell : "Withheld",
    );
    return { ...row, cells };
  });
  if (!displayColumns(data.headers, false, rows).length) return [];
  const notes = [...(note ? [note] : []), ...released];
  // Each sentence speaks only of what the page lacks. With no note printed over the table, that is
  // its basis; under a printed note it is the cells, which read "Withheld", and nothing is said of
  // the note.
  if (withhold)
    notes.push(
      notes.length
        ? CELLS_NOT_SHOWN
        : "The observation basis for this table is not shown in this report.",
    );
  else {
    if (unresolved) notes.push("Some observation qualifications are only available in Evidence.");
    const gated = rows.some((row, at) => row !== data.rows[at]);
    if (gated || printed.withheld) notes.push(CELLS_NOT_SHOWN);
  }
  return [{ title, table: { ...data, rows }, notes }];
}

function chartNotes(entry: OutputEntry, table: Table) {
  return qualificationBlocks(entry.sections, table.line)
    .map(({ text }) => readParagraph(typeof text === "string" ? text : "").body)
    .filter(Boolean);
}

function chartExhibit(
  entry: OutputEntry | undefined,
  heading: string,
  title: string,
  safe: SafeText,
) {
  const table = findingTable(entry, heading, []);
  return table && entry ? exhibit(table, title, safe, undefined, chartNotes(entry, table)) : [];
}

function ownerChart(entry: OutputEntry | undefined, heading: string, safe: SafeText) {
  const table = findingTable(entry, heading, []);
  if (!entry || !table) return [];
  const matches = [...(entry.output.charts ?? []), ...(entry.output.chartGaps ?? [])].filter(
    ({ table: line }) => line === table.line,
  );
  const [descriptor] = matches;
  if (
    matches.length !== 1 ||
    !descriptor ||
    typeof descriptor.title !== "string" ||
    !safe(descriptor.title) ||
    descriptor.kind === "limits"
  )
    return [];
  const clean = printableTable(table);
  const notes = chartNotes(entry, table);
  if (
    clean.withheld ||
    !safeTable(clean.table, safe) ||
    (typeof descriptor.unit === "string" && !safe(descriptor.unit)) ||
    (typeof descriptor.gap === "string" && !safe(descriptor.gap)) ||
    notes.some((body) => !safe(body))
  )
    return [];
  const sections = entry.sections
    .filter(({ heading: title }) => title === heading)
    .map((section) => ({
      ...section,
      blocks: section.blocks.map((block) => (block === table ? clean.table : block)),
    }));
  return [
    <div key={heading} className="grid min-w-0 gap-2 break-inside-avoid">
      <LegacyVisuals
        output={{ charts: [descriptor] }}
        sections={sections}
        headingLevel="h3"
        print
      />
      <ProseLines items={notes.filter(Boolean)} />
    </div>,
  ];
}

function legacyEarnings(entry: OutputEntry, safe: SafeText): Purpose | null {
  const data = legacyEarningsData(entry, safe);
  if (!data) return null;
  const {
    table,
    basisCurrent,
    basisPrior,
    basisNotes,
    definitions,
    mechanics,
    variance,
    lead,
    challenge,
  } = data;
  const note =
    `${unitLabel("USD millions")} except reported percentages. Prior ${basisPrior}. Current ${basisCurrent}. Both are labelled thirteen weeks by the issuer.`.replace(
      /\s+/g,
      " ",
    );
  const headers = table.headers.map((name) =>
    name === "Definition / source" ? "Definition" : name,
  );
  const drivers = variance.filter((body) => body !== lead && body !== challenge);
  const monitoring = readPassages(
    entry,
    ["Monitoring and method changes justified by observed output"],
    safe,
  );
  const watch = monitoring.passages
    .map(({ body }) => body)
    .filter((body) => body.startsWith("Track dated cash after distributions"));
  return {
    title: "Earnings view",
    decision: [lead, challenge],
    gap: "No results chart is shown in this report.",
    exhibits: exhibit({ ...table, headers }, "Prior and current results", safe, note),
    passages: [
      { title: "Variance drivers and guidance", bodies: drivers, withheld: mechanics.withheld },
      {
        title: "Reporting basis and limitations",
        bodies: [definitions],
        withheld: basisNotes.withheld + basisNotes.passages.length - 1,
      },
      {
        title: "What to watch",
        bodies: watch,
        withheld: monitoring.withheld + monitoring.passages.length - watch.length,
      },
    ],
  };
}

export function earningsUpdate(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
): Purpose | null {
  const entry = selectedOutput(view, "CP-1B");
  if (!entry) return null;
  const legacy = earlierScope(run) && legacyEarnings(entry, safe);
  if (legacy) return legacy;
  // This format has no bottom-line section, so the lead's own section carries the count.
  const { body: lead, withheld } = chosenPassage(view, run, entry, ["Bottom line"], safe);
  if (!lead) return null;
  const headings = ["Chart data: prior and current results", "Chart data: margin and KPI changes"];
  const charts = headings.flatMap((heading) => ownerChart(entry, heading, safe));
  return {
    title: "Earnings view",
    decision: [lead],
    withheld,
    charts,
    gap: charts.length ? undefined : "No results chart is shown in this report.",
    passages: [
      passageSection("Variance drivers and key findings", entry, ["Key findings"], safe),
      passageSection(
        "Contrary evidence and change triggers",
        entry,
        ["Contrary evidence and what would change the view"],
        safe,
      ),
      passageSection("Limitations", entry, ["Limitations"], safe),
    ],
    exhibits: headings.flatMap((heading) =>
      chartExhibit(entry, heading, heading.replace("Chart data: ", ""), safe),
    ),
  };
}

function archivedPriceTrigger(entry: OutputEntry) {
  const table = findingTable(entry, "T3.9 — Observable monitoring triggers", [
    "Trigger",
    "Threshold / Signal",
    "Why It Matters",
    "Credit / RV Impact",
    "Evidence ID",
  ]);
  const signal = "Explicit accrued/clean/dirty convention plus unrounded same-time two-way levels";
  const rows = (table?.rows ?? []).filter(
    ({ cells }) => cells[0] === "RV01 Both actual price bases and precise values resolved",
  );
  const bodies = rows.some(({ cells }) => cells[1] === signal) ? [signal] : [];
  return { title: "What would change the view", bodies, withheld: rows.length - bodies.length };
}

function maturityTicks(values: number[]) {
  const dates = [...new Set(values)].sort((a, b) => a - b);
  const first = dates[0];
  const last = dates.at(-1);
  if (first === undefined || last === undefined || !Number.isFinite(first + last)) return [];
  const pad = (last - first) / 6 || 86_400_000;
  return [
    { value: first - pad, label: "" },
    ...dates.map((value) => ({ value, label: new Date(value).toISOString().slice(0, 10) })),
    { value: last + pad, label: "" },
  ];
}

function archivedYieldFigures(table: Table, safe: SafeText) {
  const data = archivedYieldData(table, safe);
  if (!data) return [];
  const { points, dates, cases } = data;
  const xTicks = maturityTicks(dates);
  const yTicks = rangeTicks(points.map(({ y }) => y)).map(({ value, label }) => ({
    value,
    label: displayNumber(label),
  }));
  return [
    <section key="conditional-maturity" className="grid min-w-0 gap-2">
      <h3 className="font-display text-h4">Conditional yield against maturity</h3>
      <div className="grid min-w-0 gap-5 sm:grid-cols-2">
        {cases.map(({ basis, pair }) => (
          <ScatterPlot
            key={basis}
            title={basis}
            othersName="Notes"
            x={{ title: "Maturity", short: "maturity", ticks: xTicks }}
            y={{ title: "Yield, %", short: "yield", ticks: yTicks }}
            points={pair}
            table={{
              head: ["Instrument", "Maturity", "Yield, %"],
              rows: pair.map(({ name, xText, yText }) => ({ label: name, cells: [xText, yText] })),
            }}
          />
        ))}
      </div>
    </section>,
  ];
}

function marketYieldChart(entry: OutputEntry, table: Table) {
  const [first] = table.rows;
  if (
    !first ||
    !table.rows.every(
      ({ cells }) =>
        cells[3] === first.cells[3] && cells[4] === first.cells[4] && cells[6] === first.cells[6],
    )
  )
    return [];
  const descriptors = [...(entry.output.charts ?? []), ...(entry.output.chartGaps ?? [])].filter(
    (descriptor) => descriptor.table === table.line,
  );
  const [descriptor] = descriptors;
  if (
    descriptors.length !== 1 ||
    descriptor?.kind !== "scatter" ||
    descriptor.gap ||
    descriptor.label !== 0 ||
    descriptor.date !== 1 ||
    descriptor.yield !== 2 ||
    descriptor.quoted !== 4 ||
    descriptor.source !== 5 ||
    descriptor.unit !== "%"
  )
    return [];
  const points = table.rows.map(({ cells: [name = "", xText = "", yText = ""] }) => ({
    name,
    x: Date.parse(xText),
    y: amount(yText),
    xText,
    yText,
  }));
  if (!distinct(points.map(({ name }) => name))) return [];
  const xTicks = maturityTicks(points.map(({ x }) => x));
  if (xTicks.length > 8) return [];
  return [
    <ScatterPlot
      key="dated-yield"
      as="h3"
      title="Dated yields against maturity"
      note={[first.cells[6], first.cells[3], first.cells[4]].join(" · ")}
      othersName="Notes"
      x={{ title: "Maturity date", short: "maturity", ticks: xTicks }}
      y={{ title: "Yield, %", short: "yield", ticks: rangeTicks(points.map(({ y }) => y)) }}
      points={points}
      table={{
        head: ["Instrument", "Maturity date", "Yield, %"],
        rows: points.map(({ name, xText, yText }) => ({ label: name, cells: [xText, yText] })),
      }}
    />,
  ];
}

export function relativeValue(view: ReportView, run: PublishedRun, safe: SafeText): Purpose | null {
  const data = relativeValueData(view, run, safe);
  if (!data) return null;
  if (data.kind === "archived") {
    const charts = archivedYieldFigures(data.table, safe);
    if (!charts.length) return null;
    return {
      title: data.title,
      decision: data.decision,
      withheld: data.withheld,
      passages: [archivedPriceTrigger(data.comparison)],
      restrictions: data.restrictions,
      overview: data.overview,
      charts,
      gap: data.gap,
      exhibits: [
        ...exhibit(data.table, "Conditional yield observations", safe),
        ...exhibit(
          data.marks,
          "Issuer evaluated marks and security terms",
          safe,
          "Quote basis and executable depth are not shown in this report.",
        ),
      ],
    };
  }
  return {
    title: data.title,
    decision: data.decision,
    restrictions: data.restrictions,
    overview: data.overview,
    charts: marketYieldChart(data.market, data.observations.table),
    gap: data.gap,
    exhibits: exhibit(data.observations.table, "Dated market observations", safe),
  };
}

function publishedCharts(
  view: ReportView,
  choices: readonly (readonly [string, string])[],
  safe: SafeText,
) {
  return choices.flatMap(([module, heading]) =>
    ownerChart(selectedOutput(view, module), heading, safe),
  );
}

/**
 * The reference check for what a module wrote in or beside a table. A register row id passes the
 * publication check, so text that still cites a source as `drawnAs` shows it is refused too (D165).
 */
function uncited(safe: SafeText, drawnAs: (text: string) => string): SafeText {
  return (text) => (citesSource(drawnAs(text)) ? "" : safe(text));
}

/** The table with each bracket that only cites left out of its headings and cells (`drawnAmount`). */
function withoutIds(table: Table): Table {
  const drawn = (text: string) => drawnAmount(text) ?? text;
  return {
    ...table,
    headers: table.headers.map(drawn),
    rows: table.rows.map((row) => ({ ...row, cells: row.cells.map(drawn) })),
  };
}

/**
 * A table a module wrote under a looked-for heading, without register ids: what still cites after
 * the module codes are drawn as names reads "Withheld" or is left out, and the exhibit says so.
 */
function writtenExhibit(
  table: Table,
  title: string,
  safe: SafeText,
  qualifications: readonly string[],
  withhold: boolean,
) {
  const check = uncited(safe, readerText);
  return exhibit(withoutIds(table), title, check, undefined, qualifications, withhold);
}

// The sentence a table note opens with when it states the reporting unit of the table's amounts.
const UNIT_NOTE = /^Amounts are .+? unless stated otherwise\./;

/**
 * The notes of a table and whether they release its amounts. The notes are every text block of the
 * table's own section that is not a method note, before and after the table, in published order.
 * They are printed all or none: none when one of them fails the reference check. A section that
 * holds a second table gives its text to neither, since nothing says which table a paragraph
 * qualifies. The amounts are released only with the notes, and only when the first of them opens
 * with the unit sentence.
 */
function tableNotes(entry: OutputEntry | undefined, table: Table | undefined, safe: SafeText) {
  const section = table && entry?.sections.find(({ blocks }) => blocks.includes(table));
  if (!section || section.blocks.filter(({ type }) => type === "table").length !== 1)
    return { notes: [], released: false };
  const notes = purposeSectionParagraphs(section).map(({ body }) => body);
  const check = uncited(safe, readerText);
  if (!notes.every((body) => Boolean(check(body)))) return { notes: [], released: false };
  return { notes, released: UNIT_NOTE.test(plainText(notes[0] ?? "")) };
}

/** Every table the module wrote under the heading among its findings; none when one is ragged. */
function headedTables(entry: OutputEntry, heading: string) {
  const tables = classifySections(entry.sections)
    .filter(
      ({ role, section }) =>
        (role === "finding" || role === "drawing") && section.heading === heading,
    )
    .flatMap(({ section }) => section.blocks)
    .filter((block): block is Table => block.type === "table");
  const whole = tables.every((table) =>
    table.rows.every((row) => row.cells.length === table.headers.length),
  );
  return whole ? tables : [];
}

type BuildExhibit = (entry: OutputEntry, table: Table, title: string) => Exhibit[];

/** The module's tables under the heading as exhibits; a second one is numbered. */
function writtenExhibits(
  entry: OutputEntry | undefined,
  heading: string,
  title: string,
  build: BuildExhibit,
) {
  if (!entry) return [];
  return headedTables(entry, heading).flatMap((table, at) =>
    build(entry, table, at ? `${title}, table ${String(at + 1)}` : title),
  );
}

/**
 * A table printed with the text of its own section. When the section holds a second table, nothing
 * says which one a paragraph qualifies: none is printed over either and their amounts are withheld.
 */
function qualified(safe: SafeText, drawn = (table: Table) => table): BuildExhibit {
  return (entry, table, title) => {
    const section = entry.sections.find(({ blocks }) => blocks.includes(table));
    const notes = section ? purposeSectionParagraphs(section).map(({ body }) => body) : [];
    const shared =
      notes.length > 0 && section?.blocks.filter((b) => b.type === "table").length !== 1;
    return writtenExhibit(drawn(table), title, safe, shared ? [] : notes, shared);
  };
}

/** A method register: its id, the title it is drawn under and the columns that identify it. */
type Register = readonly [id: string, title: string, ...headers: string[]];

const STRESS_REGISTERS: readonly Register[] = [
  ["T2DS.1", "Stress scenarios"],
  ["T2DS.4", "Stressed flows and metrics"],
];
const BREAK_REGISTERS: readonly Register[] = [["T2DS.6", "Break points"]];
const RUNWAY_REGISTERS: readonly Register[] = [
  ["T2E.5", "Liquidity bridge", "Bridge Item", "Amount"],
  ["T2E.6", "Cash runway", "Calculation", "Result"],
];
const MATURITY_REGISTERS: readonly Register[] = [
  ["T3D.2", "Instrument maturities", "Instrument", "Amount", "Maturity Date"],
];

/** A register's scenario key, which the stressed metrics' columns name, loses the "ID" hiding it. */
function scenarioKey(table: Table): Table {
  const headers = table.headers.map((name) => (name === "Scenario ID" ? "Scenario" : name));
  return { ...table, headers };
}

function registerExhibit(
  entry: OutputEntry | undefined,
  [id, title, ...headers]: Register,
  safe: SafeText,
) {
  const table = entry && registerTable(entry, id, headers);
  if (!entry || !table?.rows.every(({ cells }) => cells.length === table.headers.length)) return [];
  // A register is held to its text as written, so a module code in it still cites: the row's cells
  // read "Withheld" and a citing note is left out, each stated by the exhibit.
  const asWritten = uncited(safe, (text) => text);
  // The section's notes are found by the table as written; the copy without ids is what is drawn.
  return qualified(asWritten, scenarioKey)(entry, table, title);
}

type Slot = readonly [name: string, drawn: Exhibit[]];

/**
 * D165: where no table is written under the looked-for heading, the module registers that hold the
 * information are drawn, and each absent one is named; with none of them, the looked-for table is.
 */
function writtenOrRegisters(
  name: string,
  found: Exhibit[],
  entry: OutputEntry | undefined,
  registers: readonly Register[],
  safe: SafeText,
): Slot[] {
  if (found.length) return [[name, found]];
  const slots = registers.map((register): Slot => {
    return [register[1].toLowerCase(), registerExhibit(entry, register, safe)];
  });
  return slots.some(([, drawn]) => drawn.length) ? slots : [[name, []]];
}

const drawnIn = (slots: readonly Slot[]) => slots.flatMap(([, drawn]) => drawn);

function missingTables(slots: readonly (readonly [string, readonly Exhibit[]])[]) {
  return slots
    .filter(([, found]) => !found.length)
    .map(([name]) => `No ${name} table is shown in this report.`);
}

export function covenantRefinancing(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
): Purpose | null {
  const leads = covenantLeads(view, run, safe);
  if (!leads) return null;
  const { cash, funding, legal, opening, refinancing, covenant, lead } = leads;
  const need = "Refinancing need by maturity";
  const maturities = writtenOrRegisters(
    "refinancing need by maturity",
    writtenExhibits(funding, need, need, qualified(safe)),
    funding,
    MATURITY_REGISTERS,
    safe,
  );
  // The runway table prints its notes only with its amounts. The liquidity module's funding-gap
  // table prints notes that pass the check even while its amounts are withheld for want of the unit
  // sentence. The refinancing module's funding-gap register carries its currency and scale.
  const heading = "Liquidity and cash runway";
  const headedRunway = writtenExhibits(cash, heading, heading, (entry, table, title) => {
    const { notes, released } = tableNotes(entry, table, safe);
    return writtenExhibit(table, title, safe, released ? notes : [], !released);
  });
  const runway = writtenOrRegisters(
    heading.toLowerCase(),
    headedRunway,
    cash,
    RUNWAY_REGISTERS,
    safe,
  );
  const illustrations = writtenExhibits(
    cash,
    "Funding gap",
    "Funding gap illustrations",
    (entry, table, title) => {
      const { notes, released } = tableNotes(entry, table, safe);
      return writtenExhibit(table, title, safe, notes, !released);
    },
  );
  const gaps = [
    ...writtenExhibits(funding, "Funding gap", "Funding gap", qualified(safe)),
    ...illustrations,
  ];
  // The not-shown sentence is decided by the same lookups that draw the headroom chart and table.
  const headroomHeading = "Chart data: covenant headroom";
  const headroomChart = ownerChart(legal, headroomHeading, safe);
  const headroomTable = chartExhibit(legal, headroomHeading, "Covenant headroom", safe);
  const charts = [
    ...headroomChart,
    ...publishedCharts(
      view,
      [
        ["CP-3C", "Chart data: refinancing need"],
        ["CP-2D", "Chart data: liquidity bridge"],
      ],
      safe,
    ),
  ];
  return {
    title: "Funding and lender implications",
    decision: [lead],
    restrictions:
      headroomChart.length || headroomTable.length
        ? []
        : ["No covenant headroom table is shown in this report."],
    charts,
    gap: charts.length
      ? undefined
      : "No maturity, covenant headroom or liquidity chart is shown in this report.",
    missing: missingTables([...maturities, ...runway, ["funding gap", gaps]]),
    exhibits: [...drawnIn(maturities), ...drawnIn(runway), ...gaps, ...headroomTable],
    passages: [
      chosenSection("Liquidity view", opening, lead),
      chosenSection("Refinancing need", refinancing, lead),
      chosenSection("Covenant view", covenant, lead),
      passageSection(
        "Contrary evidence and funding risks",
        cash,
        [
          "Contrary evidence and what would change the view",
          "Assessment, pinch point and contrary case",
        ],
        safe,
      ),
      passageSection("Limitations", funding, ["Limitations"], safe),
    ],
  };
}

export function distressedRestructuring(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
): Purpose | null {
  const leads = distressedLeads(view, run, safe);
  if (!leads) return null;
  const { downside, workout, opening, path, lead } = leads;
  const headed = (name: string, registers: readonly Register[]) => {
    const found = writtenExhibits(downside, name, name, qualified(safe));
    return writtenOrRegisters(name.toLowerCase(), found, downside, registers, safe);
  };
  const stress = headed("Downside stress", STRESS_REGISTERS);
  const breaks = headed("Break points", BREAK_REGISTERS);
  // The not-shown sentence is decided by the same lookups that draw the recovery chart and table.
  const recoveryHeading = "Chart data: recovery by class";
  const recoveryChart = ownerChart(workout, recoveryHeading, safe);
  const recoveryTable = chartExhibit(workout, recoveryHeading, "Recovery by class", safe);
  const contrary = passageSection(
    "Contrary evidence and change triggers",
    downside,
    [
      "Contrary evidence and what would change the view",
      "Interpretation, causal sequence and strongest challenge",
    ],
    safe,
  );
  const charts = [
    ...recoveryChart,
    ...publishedCharts(
      view,
      [
        ["CP-4C", "Chart data: value allocation — scenario 1"],
        ["CP-4C", "Chart data: value allocation — scenario 2"],
        ["CP-4C", "Chart data: value allocation — scenario 3"],
        ["CP-2D", "Chart data: liquidity bridge"],
      ],
      safe,
    ),
  ];
  return {
    title: "Distress assessment",
    decision: [lead],
    restrictions: !workout
      ? ["No restructuring path section or class recovery table is shown in this report."]
      : recoveryChart.length || recoveryTable.length
        ? []
        : ["No class recovery table is shown in this report."],
    charts,
    gap: charts.length ? undefined : "A runway or recovery chart is not shown in this report.",
    missing: missingTables([...stress, ...breaks]),
    exhibits: [...drawnIn(stress), ...drawnIn(breaks), ...recoveryTable],
    passages: [
      chosenSection("Distress gate", opening, lead),
      chosenSection("Restructuring path", path, lead),
      passageSection("Downside view", downside, ["Downside view", "Key findings"], safe),
      {
        ...contrary,
        bodies: contrary.bodies.map((body) =>
          body.replace(/ The forward path belongs to the forecast consumer\.$/, ""),
        ),
      },
      passageSection("Limitations", downside, ["Limitations"], safe),
    ],
  };
}

function PortfolioExhibit({
  entry,
  run,
  table,
  notes,
}: {
  entry: OutputEntry;
  run: PublishedRun;
  table: Table;
  notes: string[];
}) {
  const basis = usePortfolioBasis();
  const waiting = usePortfolioBasisLoading();
  const failed = usePortfolioBasisFailed();
  const observed =
    basis?.folder === run.folder &&
    basis.asOf === run.asOf &&
    basis.output === entry.output.id &&
    basis.sha256 === entry.output.sha256 &&
    Array.isArray(basis.tableLines) &&
    basis.tableLines.includes(table.line);
  const chart = observed
    ? portfolioLimits(
        {
          line: table.line,
          headers: table.headers,
          rows: table.rows.map(({ cells }) => cells),
          evidenceInDrawer: true,
        },
        basis,
        { title: "Portfolio exposure and limits", as: "h3" },
      )
    : null;
  if (waiting) return <p role="status">Checking portfolio evidence…</p>;
  if (!chart && failed) return <p>The portfolio basis could not be loaded.</p>;
  if (!chart) return <p>The portfolio exposure and limits chart is not shown in this report.</p>;
  return (
    <section className="grid min-w-0 gap-2">
      {chart}
      <ProseLines items={notes} />
    </section>
  );
}

const ISO_DATE = /\b\d{4}-\d{2}-\d{2}\b/g;

// A limits basis or note is printed only when it is dated the run's as-of date. The proposed
// exposure column is withheld, and delivery cannot tell from its words whether the text restates
// it, so it must also state no figure besides that date.
function currentBasis(text: string, asOf: string | null) {
  const dates: string[] = text.match(ISO_DATE) ?? [];
  return (
    dates.length > 0 &&
    dates.every((date) => date === asOf) &&
    !/\d/.test(text.replace(ISO_DATE, ""))
  );
}

function portfolioFigure(entry: OutputEntry, run: PublishedRun, safe: SafeText) {
  const heading = "Chart data: portfolio limits";
  const table = findingTable(entry, heading, [
    "Limit",
    "Current exposure",
    "Proposed exposure",
    "Limit value",
  ]);
  if (
    !table ||
    entry.output.charts?.filter(
      ({ table: line, kind, gap }) => line === table.line && kind === "limits" && !gap,
    ).length !== 1
  )
    return [];
  const clean = printableTable(table);
  const notes = chartNotes(entry, table);
  const basis = clean.table.headers.indexOf("Basis and limitation");
  const drawn = limitsAsDrawn(clean.table, run.pathway);
  // What still cites as drawn, such as a row id in a limit's name, leaves the chart not shown.
  const asDrawn = uncited(safe, (text) => text);
  if (
    clean.withheld ||
    !safeTable(clean.table, safe) ||
    !safeTable(drawn, asDrawn) ||
    !clean.table.rows.every(({ cells }) => currentBasis(cells[basis] ?? "", run.asOf)) ||
    notes.some((note) => !uncited(safe, readerText)(note) || !currentBasis(note, run.asOf))
  )
    return [];
  return [
    <PortfolioBasisProvider key={heading} folder={run.folder} enabled>
      <PortfolioExhibit entry={entry} run={run} table={drawn} notes={notes} />
    </PortfolioBasisProvider>,
  ];
}

/**
 * The limits table as the chart draws it, which is text as given: the proposed exposure withheld,
 * brackets that only cite left out and module codes named (D165).
 */
function limitsAsDrawn(table: Table, pathway?: string | null): Table {
  const proposal = table.headers.indexOf("Proposed exposure");
  const cited = withoutIds(table);
  const rows = cited.rows.map((row) => ({
    ...row,
    cells: row.cells.map((cell, at) => (at === proposal ? "Withheld" : readerText(cell, pathway))),
  }));
  return { ...cited, rows };
}

const HOLDING_HEADERS = [
  "XML ordinal / CUSIP",
  "ISIN",
  "Maturity",
  "Reported coupon %",
  "Par USD",
  "Value USD",
  "Reported %NAV",
  "Value on loan USD",
];

function portfolioHoldings(position: OutputEntry, safe: SafeText) {
  const holdings = findingTable(
    position,
    "T3C.0 — Actual held-instrument evidence",
    HOLDING_HEADERS,
  );
  if (!holdings || holdings.headers.join("|") !== HOLDING_HEADERS.join("|")) return [];
  const rows = holdings.rows.flatMap(
    ({
      line,
      cells: [
        ,
        isin = "",
        maturity = "",
        coupon = "",
        par = "",
        value = "",
        exposure = "",
        loan = "",
      ],
    }) => {
      if (
        !/^[A-Z]{2}[A-Z0-9]{9}\d$/.test(isin) ||
        !reportDate(maturity) ||
        ![coupon, par, value, exposure].every((cell) => /^\d+(?:\.\d+)?$/.test(cell)) ||
        (!/^\d+(?:\.\d+)?$/.test(loan) && loan !== "0; source reports not on loan")
      )
        return [];
      return [{ line, cells: [isin, maturity, coupon, par, value, exposure, loan] }];
    },
  );
  return rows.length === holdings.rows.length
    ? exhibit(
        { ...holdings, headers: HOLDING_HEADERS.slice(1), rows },
        "Reported held positions",
        safe,
      )
    : [];
}

/** The retained holdings shape where it matches, else the table as the module wrote it. */
function heldPositions(position: OutputEntry, safe: SafeText) {
  const retained = portfolioHoldings(position, safe);
  if (retained.length) return retained;
  const heading = "T3C.0 — Actual held-instrument evidence";
  return writtenExhibits(position, heading, "Reported held positions", qualified(safe));
}

export function portfolioDecision(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
): Purpose | null {
  const data = portfolioDecisionData(view, run, safe);
  if (!data) return null;
  const charts = portfolioFigure(data.committee, run, safe);
  if (data.kind === "archived") {
    const gap = "No portfolio limits chart is shown in this report.";
    return {
      title: data.title,
      decision: data.decision,
      withheld: data.withheld,
      restrictions: data.restrictions,
      overview: data.overview,
      charts,
      gap: charts.length ? undefined : gap,
      exhibits: data.holdingsEntry ? portfolioHoldings(data.holdingsEntry, safe) : undefined,
      passages: data.passages,
    };
  }
  const holdings = data.stop?.whole ? [] : heldPositions(data.position, safe);
  return {
    title: data.title,
    decision: data.decision,
    restrictions: data.restrictions,
    overview: data.overview,
    charts,
    gap: charts.length ? undefined : "No portfolio limits chart is shown in this report.",
    missing: data.stop?.whole ? [] : missingTables([["reported held positions", holdings]]),
    exhibits: holdings,
    passages: [
      passageSection("Committee challenge", data.committee, ["Committee challenge"], safe),
      passageSection(
        "Contrary evidence and change triggers",
        data.committee,
        ["Contrary evidence and what would change the view"],
        safe,
      ),
      passageSection("Limitations", data.committee, ["Limitations"], safe),
    ],
  };
}
