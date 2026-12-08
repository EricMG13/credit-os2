import { reportDate } from "../issuerEntry";
import {
  classifySections,
  methodNote,
  readParagraph,
  type Block,
  type OutputEntry,
  type PublishedRun,
  type Section,
  type Table,
} from "../publishedReport";
import {
  decisionTreatment,
  scopedLead,
  selectedOutput,
  UNAVAILABLE_DECISION,
  type SpecialistOverview,
} from "../report/frontPage";
import { namedTable, type ReportView } from "../reportView";
import { plainText } from "../richText";
import { amount, distinct } from "../visuals/visualData";

export type SafeText = (text: string) => string;
type PurposePassage = SpecialistOverview["findings"][number];

function designatedPurposeView(view: ReportView, run: PublishedRun) {
  if (run.publicationVerified !== true || view.folder !== run.folder) return null;
  const entries = view.entries.filter(
    ({ output }) =>
      run.modules[output.module]?.default === output.id && /^[a-f0-9]{64}$/.test(output.sha256),
  );
  return { ...view, entries };
}

export function purposeHeaderMeta(view: ReportView, run: PublishedRun, safe: SafeText) {
  const issuer = safe(view.catalogue?.name || run.issuerHeading || run.issuer);
  const date = run.asOf && reportDate(run.asOf);
  const selected = designatedPurposeView(view, run);
  if (!issuer || !date || !selected) return null;
  const period = safe(view.catalogue?.period || run.period);
  return {
    issuer,
    ticker: safe(view.catalogue?.ticker ?? ""),
    date,
    period: period === date || /^As of\s/i.test(period) ? "" : period,
    selected,
  };
}

function locatedPassage(entry: OutputEntry, line: number, body: string): PurposePassage {
  const { id, module, sha256 } = entry.output;
  return { owner: { id, module, sha256 }, line, body };
}

export function purposeSectionParagraphs(section: Section): { line: number; body: string }[] {
  return section.blocks.flatMap((block) => {
    if (block.type !== "text") return [];
    const { body } = readParagraph(block.text);
    return body && !methodNote(plainText(body)) ? [{ line: block.line, body }] : [];
  });
}

/** The module's passages under the headings as written, method notes left out. */
function writtenPassages(entry: OutputEntry, headings: readonly string[]) {
  return classifySections(entry.sections)
    .filter(
      ({ role, section }) =>
        (role === "finding" || role === "passage") && headings.includes(section.heading),
    )
    .flatMap(({ section }) =>
      purposeSectionParagraphs(section).map(({ line, body }) => locatedPassage(entry, line, body)),
    );
}

/** The passages under the headings that pass the reference check, and how many it left out. */
export function readPassages(entry: OutputEntry, headings: readonly string[], safe: SafeText) {
  const written = writtenPassages(entry, headings);
  const passages = written.filter(({ body }) => Boolean(safe(body)));
  return { passages, withheld: written.length - passages.length };
}

function sectionPassages(entry: OutputEntry, headings: readonly string[], safe: SafeText) {
  return readPassages(entry, headings, safe).passages;
}

/** 1 when a module passage has text beyond the verified `printed` start that is not printed. */
function unprinted(passage: string, printed: string) {
  return passage.slice(printed.length).trim() ? 1 : 0;
}

type ChosenPassage = { body?: string; withheld: number };

/**
 * The one passage a module gives the lead or a one-passage section, and how many of its candidates
 * the reference check left out.
 */
export function chosenPassage(
  view: ReportView,
  run: PublishedRun,
  entry: OutputEntry | undefined,
  headings: readonly string[],
  safe: SafeText,
): ChosenPassage {
  if (!entry) return { withheld: 0 };
  const lead = scopedLead(view, run);
  const published =
    lead?.entry === entry && lead.passage.body !== null
      ? [{ line: lead.passage.line, body: lead.passage.body }]
      : [];
  const candidates = [
    ...published,
    ...headings
      .flatMap((heading) => writtenPassages(entry, [heading]))
      .filter(({ line }) => !published.some((passage) => passage.line === line)),
  ];
  const allowed = candidates.filter(({ body }) => Boolean(safe(body)));
  return { body: allowed[0]?.body, withheld: candidates.length - allowed.length };
}

export function findingTable(
  entry: OutputEntry | undefined,
  heading: string,
  headers: readonly string[],
  assessment: "reader" | "legacy-comparator" | "legacy-rv" = "reader",
) {
  if (!entry) return undefined;
  let main = "";
  const sections = classifySections(entry.sections).flatMap(({ role, section }) => {
    if (section.level <= 2) main = section.level === 2 ? section.heading : "";
    if (role === "finding" || role === "drawing") return [section];
    if (
      assessment === "legacy-comparator" &&
      main === "Findings" &&
      entry.output.module === "CP-1B" &&
      section.level === 3 &&
      section.heading === "Financial performance / comparator register"
    )
      return [section];
    if (
      assessment === "legacy-rv" &&
      main === "Calculations" &&
      entry.output.module === "CP-3" &&
      section.level === 3 &&
      section.heading === "Conditional yield observations"
    )
      return [section];
    return [];
  });
  const table = namedTable({ ...entry, sections }, heading, headers);
  if (
    !table ||
    (assessment !== "reader" && table.headers.join("|") !== headers.join("|")) ||
    !table.rows.every((row) => row.cells.length === table.headers.length)
  )
    return undefined;
  const addresses = entry.sections
    .flatMap(({ blocks }) => blocks)
    .filter(({ type, line }) => type === "table" && line === table.line);
  return addresses.length === 1 ? table : undefined;
}

export function safeTable(table: Table, safe: SafeText) {
  return (
    table.headers.every((cell) => Boolean(safe(cell))) &&
    table.rows.every(({ cells }) => cells.every((cell) => !cell || Boolean(safe(cell))))
  );
}

export function earlierScope(run: PublishedRun) {
  return (
    run.assessmentScope === "unverified" &&
    Boolean(run.history?.earlierFormat || run.history?.earlierMethods || run.methodChanges?.length)
  );
}

function legacyComparisonBasis(entry: OutputEntry) {
  const [request] = entry.sections.filter(
    ({ level, heading }) => level === 2 && heading === "Request",
  );
  // Only the archived owner’s period metadata belongs here. Its request and discussion are not drawn.
  const block = request?.blocks.find(
    (item): item is Extract<Block, { type: "text" }> =>
      item.type === "text" &&
      item.text.startsWith(
        "Compare the issuer's first fiscal-quarter results, preserving exact periods:",
      ),
  );
  return /current ([\s\S]+?\(\d+ inclusive days\)), prior ([\s\S]+?\(\d+ inclusive days\))\. Both are labelled thirteen weeks by the issuer\./.exec(
    block?.text ?? "",
  );
}

export function legacyEarningsData(entry: OutputEntry, safe: SafeText) {
  const table = findingTable(
    entry,
    "Financial performance / comparator register",
    ["Metric", "Prior", "Current", "Absolute change", "Change %", "Definition / source"],
    "legacy-comparator",
  );
  const basis = legacyComparisonBasis(entry);
  const basisNotes = readPassages(entry, ["Definition lock and top sheet"], safe);
  const definitions = basisNotes.passages
    .map(({ body }) => body)
    .find((body) => body.startsWith("Amounts are USD millions except reported percentages."));
  const locator = / \(H4 table \d+\)| \(text \d+\)/g;
  const mechanics = readPassages(
    entry,
    ["Variance mechanics and comparative credit evaluation"],
    (body) => safe(body.replace(locator, "")),
  );
  const variance = mechanics.passages.map(({ body }) => body.replace(locator, ""));
  const lead = variance.find((body) => body.startsWith("OCF increased"));
  const challenge = variance.find((body) => body.startsWith("The cash buffer nevertheless fell:"));
  if (!table || !basis?.[1] || !basis[2] || !definitions || !lead || !challenge) return null;
  return {
    table,
    basisCurrent: basis[1],
    basisPrior: basis[2],
    basisNotes,
    definitions,
    mechanics,
    variance,
    lead,
    challenge,
  };
}

function earningsReady(view: ReportView, run: PublishedRun, safe: SafeText) {
  const entry = selectedOutput(view, "CP-1B");
  if (!entry) return false;
  if (earlierScope(run) && legacyEarningsData(entry, safe)) return true;
  return Boolean(chosenPassage(view, run, entry, ["Bottom line"], safe).body);
}

const ARCHIVED_RV_CLEAN =
  /^(Both securities: Requires More Work; RV Unclear\. Positive comparative work now establishes what the apparent compensation difference actually depends on\. If both annual equivalents are clean, July's maturity yield exceeds March's by \d+\.\d+bp, but the same-date Treasury-tenor adjustment leaves only \d+\.\d+bp of simple residual difference\. Source fair values are rounded to USDm: an analyst nearest-million display-precision sensitivity, varying each value independently by±\d+\.\d+USDm, makes the yield gap range from [−-]\d+\.\d+ to\d+\.\d+bp\. A precise ordering is not supported in that case\.)/;
const ARCHIVED_RV_DIRTY =
  /^(If both equivalents are dirty, July's extra yield is\d+\.\d+bp and simple residual difference\d+\.\d+bp; rounding alone leaves that yield ordering positive\. That is the strongest compensation countercase for July, but neither price basis nor executable depth is established\.)/;

export function archivedYieldData(table: Table, safe: SafeText) {
  if (!safeTable(table, safe)) return null;
  const points = table.rows.map(
    ({ cells: [instrument = "", maturity = "", basis = "", value = ""] }) => ({
      name: instrument,
      x: Date.parse(maturity),
      y: amount(value),
      xText: maturity,
      yText: value,
      basis,
    }),
  );
  const dates = [...new Set(points.map(({ x }) => x))].sort((a, b) => a - b);
  const cases = ["Assume clean", "Assume dirty"].map((basis) => ({
    basis,
    pair: points.filter((point) => point.basis === basis),
  }));
  const first = dates[0];
  const last = dates.at(-1);
  if (
    first === undefined ||
    last === undefined ||
    !Number.isFinite(first + last) ||
    dates.length !== 2 ||
    new Set(points.map(({ name, x }) => JSON.stringify([name, x]))).size !== 2 ||
    cases.some(
      ({ pair }) =>
        pair.length !== 2 ||
        !distinct(pair.map(({ name }) => name)) ||
        new Set(pair.map(({ x }) => x)).size !== 2 ||
        pair.some(({ y }) => y === null),
    )
  )
    return null;
  return { points, dates, cases };
}

function archivedEvaluatedMarks(table: Table | undefined, date: string): Table | undefined {
  if (!table) return undefined;
  const columns = ["Security", "Market Level", "Market Date", "Seniority / Security"].map((name) =>
    table.headers.indexOf(name),
  );
  const [security = -1, level = -1, observed = -1, rank = -1] = columns;
  const rows = table.rows.flatMap((row) => {
    const price = /^Evaluated(\d+\.\d+) per100;/.exec(row.cells[level] ?? "")?.[1];
    const instrument = row.cells[security] ?? "";
    const ranking = (row.cells[rank] ?? "").replace(/ per A\d+$/, "");
    if (
      !price ||
      row.cells[observed] !== date ||
      !/^[A-Z][a-z]+\d{4} [A-Z]{2}[A-Z0-9]{9}\d$/.test(instrument) ||
      ![
        "Parent senior unsecured; effective/structural subordination",
        "Parent senior unsecured; no equal-covenant/guarantee assumption",
      ].includes(ranking)
    )
      return [];
    return [{ line: row.line, cells: [instrument, price, date, ranking] }];
  });
  return {
    ...table,
    headers: ["Security", "Evaluated mark per 100", "Observation date", "Rank"],
    rows,
  };
}

function archivedRelativeValueData(
  view: ReportView,
  entry: OutputEntry,
  run: PublishedRun,
  safe: SafeText,
) {
  const table = findingTable(
    entry,
    "Conditional yield observations",
    ["Instrument", "Maturity", "Price basis", "Yield, %"],
    "legacy-rv",
  );
  const disposition = "Both securities: Requires More Work; RV Unclear.";
  const written = readPassages(entry, ["Security-selection view"], safe);
  const selection = written.passages.map((passage) => ({
    ...passage,
    body: plainText(passage.body),
  }));
  const held = selection.find(({ body }) => body.startsWith(disposition));
  if (!held || !table?.rows.length || !run.asOf) return null;
  const terms = findingTable(entry, "T3.5 — Relative value table", [
    "Security",
    "Market Level",
    "Market Date",
    "Quote Quality",
    "Seniority / Security",
  ]);
  const marks = archivedEvaluatedMarks(terms, run.asOf);
  if (
    !marks?.rows.length ||
    !table.rows.every(
      ({ cells: [instrument, maturity, basis, yieldValue] }) =>
        instrument &&
        maturity &&
        reportDate(maturity) &&
        (basis === "Assume clean" || basis === "Assume dirty") &&
        yieldValue &&
        amount(yieldValue) !== null &&
        marks.rows.some(({ cells }) => cells[0]?.split(" ").at(-1) === instrument),
    )
  )
    return null;
  if (!archivedYieldData(table, safe)) return null;
  const heldBody = held.body.match(ARCHIVED_RV_CLEAN)?.[1] ?? disposition;
  const findings = [{ ...held, body: heldBody }];
  let cut = unprinted(held.body, heldBody);
  for (const passage of selection) {
    const body = passage.body.match(ARCHIVED_RV_DIRTY)?.[1];
    if (body && !findings.some(({ line }) => passage.line === line)) {
      findings.push({ ...passage, body });
      cut += unprinted(passage.body, body);
    }
  }
  const treatment = decisionTreatment(view, run, "CP-3", "instrument", safe);
  const status = treatment?.status ?? "unavailable";
  const label = status === "not shown" ? undefined : `Instrument preference ${status}`;
  const gap = "The entry level and executable yield curve are not shown in this report.";
  const hold = treatment?.status === "withheld" ? treatment.reason : "";
  return {
    kind: "archived" as const,
    comparison: entry,
    table,
    marks,
    title: label ?? "Market-implied view",
    decision: [...findings.map(({ body }) => body), ...(hold ? [hold] : [])],
    withheld: written.withheld + cut + selection.length - findings.length,
    restrictions: label ? [label] : [],
    overview: {
      title: "Published market comparison",
      findings,
      restriction: label ? { label, reason: hold || gap } : undefined,
    } satisfies SpecialistOverview,
    gap,
  };
}

const YIELD_HEADING = "Chart data: yield against maturity";
const YIELD_HEADERS = [
  "Instrument",
  "Maturity date",
  "Yield",
  "Spread",
  "Quote date",
  "Source class",
  "Reporting unit",
  "Basis and limitation",
];
const QUOTE_CLASSES = [
  "Issuer reported quote",
  "Dealer quote",
  "Exchange quote",
  "Evaluated quote",
];
const YIELD_BASES = ["Yield to maturity", "YTM", "Yield to worst", "YTW"];

function marketObservations(entry: OutputEntry, date: string, safe: SafeText) {
  const table = findingTable(entry, YIELD_HEADING, YIELD_HEADERS);
  if (!table || table.headers.join("|") !== YIELD_HEADERS.join("|")) return undefined;
  const section = entry.sections.find(({ blocks }) => blocks.includes(table));
  if (
    !section ||
    section.blocks.some((block) => block.type === "text" && readParagraph(block.text).body)
  )
    return undefined;
  const rows = table.rows.flatMap(
    ({ line, cells: [instrument, maturity, value, , quote, source, unit, basis] }) => {
      if (
        !instrument ||
        !/^[A-Z]{2}[A-Z0-9]{9}\d$/.test(instrument) ||
        !maturity ||
        !reportDate(maturity) ||
        !quote ||
        !reportDate(quote) ||
        quote > date ||
        maturity < quote ||
        !value ||
        !/^-?\d+(?:\.\d+)?$/.test(value) ||
        amount(value) === null ||
        !source ||
        !QUOTE_CLASSES.includes(source) ||
        unit !== "%" ||
        !basis ||
        !YIELD_BASES.includes(basis)
      )
        return [];
      return [{ line, cells: [instrument, maturity, value, quote, source, unit, basis] }];
    },
  );
  const observations = {
    ...table,
    headers: YIELD_HEADERS.filter((header) => header !== "Spread"),
    rows,
  };
  return rows.length && safeTable(observations, safe)
    ? { table: observations, omitted: rows.length !== table.rows.length }
    : undefined;
}

export function relativeValueData(view: ReportView, run: PublishedRun, safe: SafeText) {
  const market = selectedOutput(view, "CP-3D");
  const comparison = selectedOutput(view, "CP-3");
  if (!comparison) return null;
  const legacy = earlierScope(run) && archivedRelativeValueData(view, comparison, run, safe);
  if (legacy) return legacy;
  if (!market || !run.asOf) return null;
  const observations = marketObservations(market, run.asOf, safe);
  if (!observations) return null;
  const treatment = decisionTreatment(view, run, "CP-3", "instrument", safe);
  const status = treatment?.status ?? "unavailable";
  const label = `Instrument preference ${status}`;
  const reason = treatment?.reason ?? UNAVAILABLE_DECISION;
  const findings = observations.table.rows
    .slice(0, 2)
    .flatMap(({ line, cells: [instrument, maturity, yieldValue, quoteDate, source, , basis] }) => {
      const body = [
        instrument,
        [yieldValue, "%"].join(""),
        basis,
        quoteDate,
        maturity && `Matures ${maturity}`,
        source,
      ]
        .filter(Boolean)
        .join(" · ");
      return safe(body) ? [locatedPassage(market, line, body)] : [];
    });
  return {
    kind: "current" as const,
    market,
    observations,
    title: status === "withheld" ? label : "Market-implied view",
    decision: [reason],
    restrictions: [label],
    overview: {
      title: "Dated market observations",
      findings,
      restriction: { label, reason, screenReason: treatment?.screenReason },
    } satisfies SpecialistOverview,
    gap: observations.omitted
      ? "Other rows of the module's yield table are not shown in this report."
      : undefined,
  };
}

export function covenantLeads(view: ReportView, run: PublishedRun, safe: SafeText) {
  const cash = selectedOutput(view, "CP-2D");
  const funding = selectedOutput(view, "CP-3C");
  const legal = selectedOutput(view, "CP-4");
  const opening = chosenPassage(view, run, cash, ["Bottom line", "Liquidity view"], safe);
  const refinancing = chosenPassage(view, run, funding, ["Bottom line", "Funding gap view"], safe);
  const covenant = chosenPassage(view, run, legal, ["Bottom line"], safe);
  const lead = opening.body ?? refinancing.body ?? covenant.body;
  return lead ? { cash, funding, legal, opening, refinancing, covenant, lead } : null;
}

export function distressedLeads(view: ReportView, run: PublishedRun, safe: SafeText) {
  const downside = selectedOutput(view, "CP-2A");
  const workout = selectedOutput(view, "CP-4C");
  const opening = chosenPassage(view, run, downside, ["Bottom line", "Distress gate"], safe);
  const path = chosenPassage(view, run, workout, ["Bottom line"], safe);
  const lead = opening.body ?? path.body;
  return lead ? { downside, workout, opening, path, lead } : null;
}

const PORTFOLIO_EXPOSURE =
  /^(LQD reported [\d,]+ USD par of five ARCC notes at a combined [\d,]+\.\d+ USD value, \d+\.\d+% of matching fund NAV\. This measures the named issuer's held exposure; a small NAV share alone does not prove unused capacity, diversification compliance or easy exit\. Two notes maturing in\d{4} account for [\d,]+\.\d+ USD, \d+\.\d+% of this issuer holding's value; this is the fund's ARCC maturity grouping, not ARCC's total refinancing wall\.)/;
const PORTFOLIO_STRESS =
  /^(A purely conditional\d+%-of-par recovery assumption implies a[\d,]+\.\d+ USD loss against the held market value, \d+\.\d+ fund-NAV basis points\. No fund loss budget is supplied, so this is loss transmission, not risk-budget utilization or an actual recovery forecast\.)/;

function selectedPortfolioPassage(position: OutputEntry, pattern: RegExp, safe: SafeText) {
  return sectionPassages(position, ["Portfolio view"], safe).flatMap((passage) => {
    const full = plainText(passage.body);
    const body = full.match(pattern)?.[1];
    return body ? [{ passage: { ...passage, body }, cut: unprinted(full, body) }] : [];
  });
}

function hasDatedPortfolioEvidence(position: OutputEntry, date: string) {
  const inputs = findingTable(position, "T3C.1 — Portfolio Input Gate", [
    "Input",
    "Available / Missing",
    "Source",
    "Limitation",
    "Portfolio Impact",
  ]);
  if (inputs?.headers.join("|") !== "Input|Available / Missing|Source|Limitation|Portfolio Impact")
    return false;
  return (
    inputs.rows.filter(
      ({ cells }) =>
        cells[0] === "Holdings and denominator" &&
        cells[1] === `Available for${date}` &&
        cells[3] === "Historical fund report, not current trade inventory",
    ).length === 1
  );
}

function portfolioExposureData(view: ReportView, safe: SafeText, requiredObservation?: string) {
  const position = selectedOutput(view, "CP-3");
  if (
    !position ||
    (requiredObservation && !hasDatedPortfolioEvidence(position, requiredObservation))
  )
    return null;
  const exposures = selectedPortfolioPassage(position, PORTFOLIO_EXPOSURE, safe);
  const stresses = selectedPortfolioPassage(position, PORTFOLIO_STRESS, safe);
  const [observed] = exposures;
  const [stress] = stresses;
  const read = readPassages(position, ["Portfolio view"], safe);
  const unprintedHere = read.passages.length - stresses.length - (observed ? 1 : 0);
  return {
    position,
    observed: observed?.passage,
    conditions: stress ? [stress.passage.body] : [],
    stressCut: stress ? stress.cut + stresses.length - 1 : 0,
    withheld: read.withheld + unprintedHere + (observed?.cut ?? 0),
  };
}

const COMMITTEE_CHALLENGES: Readonly<Record<string, string>> = {
  "Winner / why":
    "Neither wins: measured footprint/loss supports analysis, but no supported RV inclusion case or proved binding breach",
  "Most important Compliance evidence":
    "No dated governing cap/budget or executable evidence supports turning those measurements into permissible capacity",
  "Sizing constraint":
    "Exact Portfolio Constraint [Insufficient Information]; no fabricated hard cap or compliance state",
  "Follow-up before conviction":
    "First obtain matching compensation/basis and actual mandate/budget; then matching issuer downside/terms/funding and executable depth/operations.",
};

function archivedCommitteeChallenge(committee: OutputEntry, safe: SafeText) {
  const memo = findingTable(committee, "CIO Final Memo", [
    "Required element",
    "Terminal portfolio view for separate delivery",
  ]);
  if (memo?.headers.length !== 2) return { rows: [], withheld: 0 };
  const known = memo.rows.filter(({ cells: [label = ""] }) =>
    Object.hasOwn(COMMITTEE_CHALLENGES, label),
  );
  const rows = known.flatMap(({ line, cells: [label = "", body = ""] }) => {
    const challenge = COMMITTEE_CHALLENGES[label];
    if (!challenge || !safe(body)) return [];
    const trusted =
      body === challenge || body.startsWith(challenge + (challenge.endsWith(".") ? " " : "."));
    if (!trusted) return [];
    const rest = body.slice(challenge.length + (challenge.endsWith(".") ? 0 : 1));
    return [{ ...locatedPassage(committee, line, challenge), cut: rest.trim() ? 1 : 0 }];
  });
  const cut = rows.reduce((sum, row) => sum + row.cut, 0);
  return { rows, withheld: known.length - rows.length + cut };
}

const PORTFOLIO_DISPOSITION = "Final Sizing Posture: Requires More Work.";
const PORTFOLIO_EXPLANATION =
  "The decision is driven by real held exposure and conditional losses alongside missing same-date compensation, mandate, loss-budget and execution evidence, because known marked value and small NAV share do not establish permissible risk capacity or executable proceeds, which implies no supported portfolio implementation or new size.";

function archivedPortfolioDecision(entry: OutputEntry, safe: SafeText) {
  return sectionPassages(entry, ["Final Sizing Posture"], safe).flatMap((passage) => {
    const body = plainText(passage.body);
    if (body !== PORTFOLIO_DISPOSITION && !body.startsWith(PORTFOLIO_DISPOSITION + " ")) return [];
    const supported = PORTFOLIO_DISPOSITION + " " + PORTFOLIO_EXPLANATION;
    const printed = body.startsWith(supported) ? supported : PORTFOLIO_DISPOSITION;
    return [{ passage: { ...passage, body: printed }, cut: unprinted(body, printed) }];
  })[0];
}

type PortfolioChallenge = ReturnType<typeof archivedCommitteeChallenge>["rows"][number];

function portfolioRestriction(
  label: string | undefined,
  hold: string,
  constraint: PortfolioChallenge | undefined,
) {
  const source = constraint && { owner: constraint.owner, line: constraint.line };
  if (!label) {
    return constraint && { label: "Sizing constraint", reason: constraint.body, source };
  }
  if (hold) return { label, reason: hold };
  if (constraint) return { label, reason: constraint.body, source };
  return { label, reason: UNAVAILABLE_DECISION };
}

const POSITION_NOT_SHOWN =
  "No portfolio passage or table of the security selection module is shown.";
const PASSAGES_NOT_SHOWN = "No portfolio passage of the security selection module is shown.";

type PositionStop = { whole: boolean; restrictions: string[]; sentences: string[] };

function positionStop(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
  committeeHeld: boolean,
): PositionStop | undefined {
  const own = decisionTreatment(view, run, "CP-3", "instrument", safe);
  if (own?.held)
    return {
      whole: true,
      restrictions: [`Instrument preference ${own.status}`],
      sentences: [own.reason, POSITION_NOT_SHOWN],
    };
  if (!committeeHeld || !selectedOutput(view, "CP-3")) return undefined;
  return { whole: false, restrictions: [], sentences: [PASSAGES_NOT_SHOWN] };
}

function positionLeft(position: ReturnType<typeof portfolioExposureData>, stop?: PositionStop) {
  if (!stop) return position;
  if (stop.whole || !position) return null;
  return { ...position, observed: undefined, conditions: [], stressCut: 0, withheld: 0 };
}

function stopOverview(
  overview: SpecialistOverview,
  stop: PositionStop | undefined,
): SpecialistOverview {
  if (!stop) return overview;
  const { label = "Portfolio passages not shown", reason, source } = overview.restriction ?? {};
  return {
    ...overview,
    restriction: { label, reason: [reason, ...stop.sentences].filter(Boolean).join(" "), source },
  };
}

function archivedPortfolioData(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
  committee: OutputEntry,
) {
  const decided = archivedPortfolioDecision(committee, safe);
  const archive = decided?.passage;
  const treatment = decisionTreatment(view, run, "CP-6", "committee", safe);
  const held = Boolean(treatment?.held);
  const hold = treatment?.held ? treatment.reason : "";
  if (!archive && !held) return null;
  const position = portfolioExposureData(view, safe, archive ? undefined : (run.asOf ?? ""));
  const historicalFinding = archive?.body === PORTFOLIO_DISPOSITION + " " + PORTFOLIO_EXPLANATION;
  if (!historicalFinding && !position?.observed) return null;
  const status = treatment?.status ?? "unavailable";
  const archiveCut = decided?.cut ?? 0;
  const stop = positionStop(view, run, safe, held);
  const shown = positionLeft(position, stop);
  const challenge = archive
    ? archivedCommitteeChallenge(committee, safe)
    : { rows: [], withheld: 0 };
  const constraint = challenge.rows.find(
    ({ body }) => body === COMMITTEE_CHALLENGES["Sizing constraint"],
  );
  const findings = [...(archive ? [archive] : []), ...(shown?.observed ? [shown.observed] : [])];
  const label = status === "not shown" ? undefined : `Portfolio action and size ${status}`;
  const restriction = portfolioRestriction(label, hold, constraint);
  const title = "Portfolio decision and sizing";
  const read = readPassages(committee, ["Final Sizing Posture"], safe);
  const posture = read.withheld + read.passages.length - (archive ? 1 : 0);
  const overview = stopOverview({ title, findings, restriction }, stop);
  return {
    kind: "archived" as const,
    committee,
    holdingsEntry: !stop?.whole && position?.observed ? position.position : undefined,
    title,
    decision: [
      ...findings.map(({ body }) => body),
      ...(hold ? [hold] : []),
      ...(stop?.sentences ?? []),
    ],
    withheld: posture + archiveCut + (shown?.withheld ?? 0),
    restrictions: [...(label ? [label] : []), ...(stop?.restrictions ?? [])],
    overview,
    passages: [
      {
        title: "Committee challenge and binding limits",
        bodies: challenge.rows.map(({ body }) => body),
        withheld: challenge.withheld,
      },
      {
        title: "Conditional stress on reported exposure",
        bodies: shown?.conditions ?? [],
        withheld: shown?.stressCut,
      },
    ],
  };
}

const PORTFOLIO_HEADINGS = ["Portfolio view", "Portfolio Fit", "Portfolio fit"];
const INPUT_GATE = "Input|Available / Missing|Source|Limitation|Portfolio Impact";

function recordsHoldings(position: OutputEntry, date: string) {
  return classifySections(position.sections)
    .filter(({ role, section }) => role !== "hidden" && /^T3C\.1(?!\d)/.test(section.heading))
    .flatMap(({ section }) => section.blocks)
    .some(
      (block) =>
        block.type === "table" &&
        block.headers.join("|") === INPUT_GATE &&
        block.rows.some(
          ({ cells: [input = "", available = ""] }) =>
            /\bholdings?\b/i.test(input) &&
            /^Available\b/.test(available) &&
            available.includes(date),
        ),
    );
}

function writtenPortfolioData(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
  committee: OutputEntry,
) {
  const treatment = decisionTreatment(view, run, "CP-6", "committee", safe);
  const position = selectedOutput(view, "CP-3");
  if (treatment?.status !== "withheld" || !position || !run.asOf) return null;
  const written = writtenPassages(position, PORTFOLIO_HEADINGS);
  if (!written.length || !recordsHoldings(position, run.asOf)) return null;
  const title = "Portfolio decision and sizing";
  const label = "Portfolio action and size withheld";
  const { reason } = treatment;
  const stop = positionStop(view, run, safe, true);
  return {
    kind: "written" as const,
    committee,
    position,
    stop,
    title,
    decision: [reason, ...(stop?.sentences ?? [])],
    restrictions: [label, ...(stop?.restrictions ?? [])],
    overview: stopOverview({ title, findings: [], restriction: { label, reason } }, stop),
  };
}

export function portfolioDecisionData(view: ReportView, run: PublishedRun, safe: SafeText) {
  const committee = selectedOutput(view, "CP-6");
  if (!committee) return null;
  return earlierScope(run)
    ? archivedPortfolioData(view, run, safe, committee)
    : writtenPortfolioData(view, run, safe, committee);
}

export function specialistOverview(
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
): SpecialistOverview | null {
  const selected = designatedPurposeView(view, run);
  if (!selected || !run.asOf || !reportDate(run.asOf)) return null;
  if (run.pathway === "relative_value")
    return relativeValueData(selected, run, safe)?.overview ?? null;
  if (run.pathway === "portfolio_decision")
    return portfolioDecisionData(selected, run, safe)?.overview ?? null;
  return null;
}

export type PurposeTemplateId =
  | "earnings-update"
  | "relative-value"
  | "covenant-refinancing"
  | "distressed-restructuring"
  | "portfolio-decision";

export function isPurposeAvailable(
  id: PurposeTemplateId,
  view: ReportView,
  run: PublishedRun,
  safe: SafeText,
) {
  const header = purposeHeaderMeta(view, run, safe);
  if (!header) return false;
  switch (id) {
    case "earnings-update":
      return earningsReady(header.selected, run, safe);
    case "relative-value":
      return relativeValueData(header.selected, run, safe) !== null;
    case "covenant-refinancing":
      return covenantLeads(header.selected, run, safe) !== null;
    case "distressed-restructuring":
      return distressedLeads(header.selected, run, safe) !== null;
    case "portfolio-decision":
      return portfolioDecisionData(header.selected, run, safe) !== null;
  }
}
