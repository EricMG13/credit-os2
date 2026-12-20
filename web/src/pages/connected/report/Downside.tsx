import { displayNumber, MISSING } from "@/utils/displayNumber";
import { readDecimal } from "@/utils/decimalText";
import { MissingMark } from "@/components/gap/MissingValue";
import { Fragment, type ReactNode, useId } from "react";
import {
  blocked,
  containsReference,
  type OutputEntry,
  type Row,
  type Table,
  unitLabel,
} from "../publishedReport";
import { namedTable } from "../reportView";
import { amount, distinct, sharePosition } from "../visuals/visualData";
import { cx } from "@/utils/cx";
import { Bento } from "./overview/Tile";
import { PublishedSource } from "./PublishedTrace";
import { BarRow, caseStyle, CompactGap, LeadFigure, LeadTile, Trace } from "./leads/parts";
import { Legend, MarkSwatch } from "./leads/kit/marks/Legend";
import { closed, readerCell, registerCandidates, uniqueColumnOf } from "./leads/read";
import { sourceOf, writtenTable } from "./leads/written";
import {
  referencesFor,
  levelLabel,
  referenceCaption,
  nearestReference,
  reachedReference,
  proFormaMark,
  isFractionMeasure,
  type DownsideReference,
} from "./downsideReferences";

const SCENARIOS = [
  "Scenario ID",
  "Name",
  "EBITDA decline s",
  "Cash-interest increase k",
  "Anchor",
  "What the assumption leaves out",
  "Category",
  "Confidence",
] as const;
/** A shock header as written in the pinned form and with its symbol bracketed ("… decline (s)"). */
export const withBracketed = (name: string) => [name, name.replace(/ (\w+)$/, " ($1)")];
const DECLINE_HEADERS = withBracketed(SCENARIOS[2]);
const INTEREST_HEADERS = withBracketed(SCENARIOS[3]);
const SCENARIOS_COMMON = SCENARIOS.filter((_, at) => at !== 2 && at !== 3);
const RESULTS = "T2DS.4 Stressed flows and metrics";
const TYPED_SCENARIOS = [
  "Scenario ID",
  "Period / scope",
  "EBITDA decline fraction s",
  "Cash-interest increase fraction k",
  "Category / confidence",
  "Anchor and omissions",
];
const TYPED_RESULTS = [
  "Scenario",
  "EBITDA (USD million)",
  "Cash interest (USD million)",
  "FCF (USD million)",
  "Total debt / EBITDA (x)",
  "Net debt / EBITDA (x)",
  "EBITDA / cash interest (x)",
  "FCF / debt (fraction)",
  "Calculation status",
];

type Scenario = {
  line: number;
  id: string;
  name: string;
  decline: string;
  interest: string;
  anchor: string;
  scope: string;
  category: string;
  confidence: string;
  anchorLabel?: string;
  scopeLabel?: string;
  /** The `Scheduled Part g` cell as written; undefined when the table has no such column. */
  scheduled?: string;
};

/** What a case's scheduled part reads as when two columns carry the header: no share, so "not readable". */
const TWO_SCHEDULED_COLUMNS = "two columns";

/**
 * The `Scheduled Part g` cell of one T2DS.1 row, the header matched as Python does
 * (`_scheduled_part_problem`): trimmed and lower-cased, no other spelling. Undefined without the
 * column, so the page stays as it was.
 */
export function scheduledCell(headers: readonly string[], cells: readonly string[]) {
  const at = headers.flatMap((header, index) =>
    header.trim().toLowerCase() === "scheduled part g" ? [index] : [],
  );
  if (at.length === 0) return undefined;
  return at.length > 1 ? TWO_SCHEDULED_COLUMNS : (cells[at[0] ?? -1] ?? "");
}

/**
 * The words for how much of the cash-interest increase the debt terms already fix, or null when
 * there is nothing to say (no column, or an increase that is not a nonzero share). `format` draws a
 * share as the page draws the increase beside it.
 */
export function scheduledWords(
  scheduled: string | undefined,
  interest: string,
  format: (share: string) => string,
) {
  const increase = sharePosition(interest);
  if (scheduled === undefined || increase === null || increase === 0) return null;
  const cell = scheduled.trim();
  if (MISSING.test(cell) || /^n\/a$/i.test(cell)) return "of which already scheduled: not stated";
  const part = sharePosition(cell);
  return part !== null && part <= increase
    ? `of which already scheduled ${format(cell)}`
    : "of which already scheduled: not readable";
}

/**
 * A register table by its id (`tableId` first, then heading prefix or exact `title`): the one
 * non-hidden table holding every named header (as written); returns undefined if `tableId` matches
 * multiple tables, and falls back to `title` only when heading lookup does not uniquely match.
 */
export function registerOrTitled(
  entry: OutputEntry,
  id: string,
  title: string,
  headers: readonly string[],
) {
  const { source, tables } = registerCandidates(entry, id, (table) =>
    headers.every((name) => table.headers.includes(name)),
  );
  if (tables.length === 1) return tables[0];
  return source === "id" ? undefined : namedTable(entry, title, headers);
}

function firstHeaderIndex(headers: readonly string[], names: readonly string[]) {
  for (const name of names) {
    const index = headers.indexOf(name);
    if (index >= 0) return index;
  }
  return -1;
}

function hasScenarioHeaders(headers: readonly string[]) {
  return (
    SCENARIOS_COMMON.every((name) => headers.includes(name)) &&
    firstHeaderIndex(headers, DECLINE_HEADERS) >= 0 &&
    firstHeaderIndex(headers, INTEREST_HEADERS) >= 0
  );
}

/** One T2DS.1 row read by header name. */
function scenario(headers: readonly string[], { line, cells }: Row): Scenario {
  const at = (name: string) => cells[headers.indexOf(name)] ?? "";
  const ofAny = (names: readonly string[]) => cells[firstHeaderIndex(headers, names)] ?? "";
  return {
    line,
    id: at("Scenario ID"),
    name: at("Name"),
    decline: ofAny(DECLINE_HEADERS),
    interest: ofAny(INTEREST_HEADERS),
    anchor: at("Anchor"),
    scope: at("What the assumption leaves out"),
    category: at("Category"),
    confidence: at("Confidence"),
    scheduled: scheduledCell(headers, cells),
  };
}

/** Authored labels for display. Each case reader retains the chosen register's row order. */
function scenarioDesignations(register: Table | undefined, cases: readonly Scenario[]) {
  const designations = new Map<string, string>();
  if (!register) return designations;
  const column = uniqueColumnOf(register, "Designation");
  if (column < 0) return designations;
  for (const [row, { id }] of cases.entries()) {
    const designation = register.rows[row]?.cells[column]?.trim() ?? "";
    if (/^(Control|Sensitivity|Downside)$/iu.test(designation)) designations.set(id, designation);
  }
  return designations;
}

function typedScenarioCases(entry: OutputEntry, register: Table): Scenario[] {
  if (!TYPED_SCENARIOS.every((header) => register.headers.includes(header))) return [];
  const summary = namedTable(entry, "Downside stress", [
    "Case",
    "EBITDA fall / cash-interest increase",
  ]);
  if (!summary) return [];
  const labels = summary.rows.flatMap(({ cells }) => {
    const shock = /^\s*(\d+(?:\.\d+)?)%\s*\/\s*(\d+(?:\.\d+)?)%\s*$/.exec(cells[1] ?? "");
    return shock
      ? [
          {
            name: cells[0] ?? "",
            decline: Number(shock[1]) / 100,
            interest: Number(shock[2]) / 100,
          },
        ]
      : [];
  });
  const at = (header: string) => register.headers.indexOf(header);
  return register.rows.map(({ line, cells }) => {
    const decline = cells[at("EBITDA decline fraction s")] ?? "";
    const interest = cells[at("Cash-interest increase fraction k")] ?? "";
    const declineValue = sharePosition(decline);
    const interestValue = sharePosition(interest);
    const nameMatches = labels.filter(
      (label) =>
        declineValue !== null &&
        interestValue !== null &&
        label.decline === declineValue &&
        label.interest === interestValue,
    );
    const [category = "", confidence = ""] = (cells[at("Category / confidence")] ?? "").split("/");
    return {
      line,
      id: cells[at("Scenario ID")] ?? "",
      name: nameMatches.length === 1 ? (nameMatches[0]?.name ?? "") : "",
      decline,
      interest,
      anchor: cells[at("Period / scope")] ?? "",
      scope: cells[at("Anchor and omissions")] ?? "",
      category: category.trim(),
      confidence: (confidence.split(";")[0] ?? "").trim(),
      anchorLabel: "Period / scope",
      scopeLabel: "Anchor and omissions",
    };
  });
}

function typedMetricMatrix(entry: OutputEntry): Table | undefined {
  const results = registerOrTitled(entry, "T2DS.4", "T2DS.4 Stressed metrics", TYPED_RESULTS);
  if (!results?.rows.length || results.headers.join("|") !== TYPED_RESULTS.join("|")) return;
  const scenarioAt = results.headers.indexOf("Scenario");
  const ids = results.rows.map(({ cells }) => cells[scenarioAt] ?? "");
  if (!distinct(ids)) return;
  const metrics = TYPED_RESULTS.slice(1);
  return {
    ...results,
    headers: ["Metric", ...ids, "Source"],
    rows: metrics.map((metric, index) => ({
      // Each transposed metric now spans every scenario row; trace to the register header.
      line: results.line,
      cells: [metric, ...results.rows.map(({ cells }) => cells[index + 1] ?? ""), ""],
    })),
  };
}

export function canReadDownside(entry: OutputEntry) {
  return (
    entry.output.module === "CP-2A" &&
    entry.output.state?.established !== false &&
    !blocked(entry) &&
    !entry.output.parseError
  );
}

/**
 * The results as the module may write them, one row per case (`Case | <measure> … | Source`) or
 * per scenario (`Scenario ID | Name | <measure> … | Source`), turned into one row per measure
 * (`Metric | <case> … | Source`) with every cell as written.
 */
function perMeasure(table: Table, skip: readonly string[] = []): Table {
  const measureIndexes = table.headers
    .slice(1, -1)
    .flatMap((header, offset) => (skip.includes(header) ? [] : [offset + 1]));
  const rows = table.rows;
  return {
    ...table,
    headers: ["Metric", ...rows.map(({ cells }) => cells[0] ?? ""), "Source"],
    rows: measureIndexes.map((col) => ({
      // A transposed measure spans all source rows.
      line: table.line,
      cells: [table.headers[col] ?? "", ...rows.map(({ cells }) => cells[col] ?? ""), ""],
    })),
  };
}

/** The scenario register as the module may write it (`Case` = "<id> <name>", `Classification / confidence`). */
function writtenCases(register: Table) {
  const at = (name: string) => register.headers.indexOf(name);
  const [decline, interest, kind, anchor, scope] = [
    "EBITDA decline fraction s",
    "Cash-interest increase fraction k",
    "Classification / confidence",
    "Anchor and selection rationale",
    "Exclusions",
  ].map(at);
  if (register.headers[0] !== "Case" || [decline, interest, kind, anchor, scope].includes(-1))
    return [];
  return register.rows.map(({ line, cells }) => {
    const [id = "", ...words] = (cells[0] ?? "").trim().split(/\s+/);
    const [category = "", confidence = ""] = (cells[kind ?? 0] ?? "")
      .split(";")
      .map((part) => part.trim());
    return {
      line,
      id,
      name: words.join(" "),
      decline: cells[decline ?? 0] ?? "",
      interest: cells[interest ?? 0] ?? "",
      anchor: cells[anchor ?? 0] ?? "",
      scope: cells[scope ?? 0] ?? "",
      category,
      confidence,
    };
  });
}

export function downsideView(entry: OutputEntry) {
  if (!canReadDownside(entry)) return null;
  const found = registerOrTitled(entry, "T2DS.4", RESULTS, ["Metric", "Source"]);
  const byCase = found ? undefined : registerOrTitled(entry, "T2DS.4", RESULTS, ["Case", "Source"]);
  const typed = !found && !byCase ? typedMetricMatrix(entry) : undefined;
  const byScenario =
    !found && !byCase && !typed
      ? registerOrTitled(entry, "T2DS.4", "T2DS.4 Stressed metrics", ["Scenario ID", "Source"])
      : undefined;
  const matrix =
    found ??
    (byCase?.headers[0] === "Case" ? perMeasure(byCase) : undefined) ??
    typed ??
    (byScenario?.headers[0] === "Scenario ID" && byScenario.headers.at(-1) === "Source"
      ? perMeasure(byScenario, ["Name", "Designation"])
      : undefined);
  if (!matrix?.rows.length || matrix.headers[0] !== "Metric" || matrix.headers.at(-1) !== "Source")
    return null;
  const names = matrix.headers.slice(1, -1);
  const register = registerOrTitled(entry, "T2DS.1", "T2DS.1 Scenarios", SCENARIOS_COMMON);
  const matchedRegister = register && hasScenarioHeaders(register.headers) ? register : undefined;
  const written = registerOrTitled(entry, "T2DS.1", "T2DS.1 Scenario assumptions", ["Case"]);
  const typedRegister = !matchedRegister
    ? registerOrTitled(entry, "T2DS.1", "T2DS.1 Scenarios", TYPED_SCENARIOS)
    : undefined;
  const cases: Scenario[] = matchedRegister
    ? matchedRegister.rows.map((row) => scenario(matchedRegister.headers, row))
    : written
      ? writtenCases(written)
      : typedRegister
        ? typedScenarioCases(entry, typedRegister)
        : [];
  const control = cases.filter(
    ({ decline, interest }) => sharePosition(decline) === 0 && sharePosition(interest) === 0,
  );
  const consistent =
    cases.length > 1 &&
    distinct(cases.map(({ id }) => id)) &&
    distinct(cases.map(({ name }) => name)) &&
    distinct(names) &&
    names.length === cases.length &&
    cases.every(
      ({ id, name, decline, interest }) =>
        names.includes(id) &&
        !containsReference(name) &&
        sharePosition(decline) !== null &&
        sharePosition(interest) !== null,
    ) &&
    control.length === 1;
  const scenarioRegister = matchedRegister ?? written ?? typedRegister;
  const matchedCases = consistent ? cases : [];
  return {
    matrix,
    registerLine: scenarioRegister?.line,
    control: consistent ? control[0] : undefined,
    cases: matchedCases,
    designations: scenarioDesignations(scenarioRegister, matchedCases),
  };
}

/** A fraction paired with an agreeing parenthetical percent ("0.2071 (20.71%)"); null on mismatch. */
export function fractionWithPercent(cell: string): number | null {
  const numeric = cell.trim().replaceAll("−", "-");
  const match = /^(-?\d+(?:\.\d+)?) \((-?\d+(?:\.\d+)?)%\)$/.exec(numeric);
  if (!match) return null;
  const value = Number(match[1]);
  const percent = Number(match[2]);
  return Number.isFinite(value) &&
    Number.isFinite(percent) &&
    Math.abs(percent - value * 100) < 1e-10
    ? value
    : null;
}

/** A stressed measure's cell as a number on the measure's stated unit; null when it does not read. */
function position(measure: string, cell: string) {
  const unit = /\(([A-Z]{3}) millions?\)$/.exec(measure)?.[1];
  if (!unit && !isFractionMeasure(measure) && !/\((?:x|%)\)$/.test(measure)) {
    // A measure with no stated unit: a cell opening with a multiple ("6.53x", "4.88x; pro forma 6.02x")
    // or a validated fraction-with-percent ("0.2071 (20.71%)") is read on that stated unit.
    const multiple = /^(-?\d+(?:\.\d+)?)x(?:;|$)/.exec(cell.trim())?.[1];
    if (multiple !== undefined) return amount(multiple);
    return fractionWithPercent(cell);
  }
  const numeric = cell.replaceAll("−", "-");
  if (/\(x\)$/u.test(measure)) return amount(numeric.split(";")[0] ?? "", "x");
  if (/\(%\)$/u.test(measure)) return amount(numeric, "%");
  const direct = amount(numeric);
  if (direct !== null) return direct;
  if (isFractionMeasure(measure)) return fractionWithPercent(numeric);
  if (!unit) return null;
  const match = /^(-?\d[\d,]*(?:\.\d+)?) \((-?)([A-Z]{3}) (\d[\d,]*(?:\.\d+)?) million\)$/.exec(
    numeric,
  );
  if (!match || match[3] !== unit) return null;
  const exact = amount(match[1] ?? "");
  const rounded = amount(`${match[2] ?? ""}${match[4] ?? ""}`);
  return exact !== null && rounded !== null && Math.abs(exact - rounded) <= 0.005000001
    ? exact
    : null;
}

/** Title case for a published scenario name, preserving existing acronyms. */
function caseName({ name }: { name: string }) {
  const label = readerCell(name);
  return (
    label.replace(/(^|[\s(/-])([a-z])/gu, (initial, prefix: string, letter: string, at: number) =>
      prefix === " " && /^(?:and|or|of|the|to|in|for)\b/u.test(label.slice(at + 1))
        ? initial
        : prefix + letter.toUpperCase(),
    ) || "Not stated"
  );
}

export function scenarioShareLabel(text: string) {
  if (sharePosition(text) === null) return text;
  const stated = /\((\d+(?:\.\d+)?%)\)$/.exec(text)?.[1];
  if (stated) return stated;
  const [whole, fraction = ""] = text.split(".");
  const digits = fraction.padEnd(2, "0");
  const integer = whole === "1" ? "100" : String(Number(digits.slice(0, 2)));
  const remainder = digits.slice(2).replace(/0+$/, "");
  return `${integer}${remainder ? `.${remainder}` : ""}%`;
}

/** A share of an axis as a CSS length, rounded only past the sixth decimal of a percent. */
export const share = (at: number) => `${String(Number((at * 100).toFixed(6)))}%`;

type CaseRole = "control" | "other";
type ChartCase = { name: string; role: CaseRole; designation?: string };
type MultiplePanel = { measure: string; bars: { text: string; value: number | null }[] };

/** A figure and nothing else ("10.00", "-5.1250", "3.1x", "12%"): it is never broken across lines. */
export const PLAIN_FIGURE = /^\(?[\u2212–-]?[$€£¥]?[\d,]+(?:\.\d+)?(?:[x%]|m)?\)?$/;

function PanelRows({
  panel,
  cases,
  levels,
}: {
  levels: readonly DownsideReference[];
  panel: MultiplePanel;
  cases: readonly ChartCase[];
}) {
  const refs = referencesFor(panel.measure, levels);
  const values = [
    ...panel.bars.flatMap(({ text, value }) => {
      const mark = proFormaMark(panel.measure, text);
      return value === null ? [] : mark ? [value, mark.value] : [value];
    }),
    ...refs.map(({ value }) => value),
  ];
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const span = max - min || 1;
  const at = (value: number) => (value - min) / span;
  const zero = at(0);
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <h4 className="text-caption font-medium wrap-anywhere text-text-secondary">
        {measureName(panel.measure)}
      </h4>
      <ul className="flex flex-col gap-2">
        {panel.bars.map((bar, index) => {
          const item = cases[index];
          const style = caseStyle(index);
          const mark = proFormaMark(panel.measure, bar.text);
          const shown = bar.value === null ? "–" : formatMeasure(panel.measure, bar.text, "inline");
          const distance =
            bar.value === null ? "" : nearestReference(bar.value, refs, panel.measure);
          const severity =
            item?.role === "control"
              ? "control"
              : bar.value !== null && reachedReference(bar.value, refs)
                ? "reached"
                : "stress";
          return (
            <li key={index} className="flex min-w-0 flex-col gap-1">
              <span className="flex items-baseline justify-between gap-3">
                <span className="flex min-w-0 items-baseline gap-1.5 text-small wrap-anywhere text-text-secondary">
                  <svg
                    viewBox="0 0 12 12"
                    width="12"
                    height="12"
                    aria-hidden="true"
                    className="flex-none translate-y-px overflow-visible"
                  >
                    <MarkSwatch kind={style.shape} tone={style.tone} x={0} y={0} />
                  </svg>
                  <span>
                    {item?.name}
                    {item?.role === "control" && !/control/i.test(item.name) && (
                      <span className="ml-1.5 rounded-ds-xs border border-border-hairline px-1 text-text-tertiary">
                        control
                      </span>
                    )}
                  </span>
                </span>
                <span
                  className={cx(
                    "text-right font-mono text-small text-text-primary tabular-nums",
                    // A plain figure never breaks inside itself ("14.2%" / "$62m"); words may wrap.
                    PLAIN_FIGURE.test(shown) ? "whitespace-nowrap" : "max-w-[60%] wrap-anywhere",
                  )}
                >
                  {shown}
                </span>
              </span>
              {bar.value !== null && (
                <BarRow
                  start={zero}
                  end={at(bar.value)}
                  zero={zero}
                  tone="neutral"
                  className={
                    severity !== "control"
                      ? severity === "reached"
                        ? "[&>[data-bar]]:bg-error-mark"
                        : "[&>[data-bar]]:bg-error-edge"
                      : undefined
                  }
                  bar={{ "data-bar": bar.text, "data-severity": severity }}
                >
                  {refs.map((ref) => (
                    <span
                      key={ref.line}
                      data-reference={ref.label}
                      data-reference-value={ref.exact}
                      title={levelLabel(ref, panel.measure)}
                      className="absolute -inset-y-0.5 border-l border-dashed border-text-secondary"
                      style={{ left: share(at(ref.value)) }}
                    />
                  ))}
                  {mark && (
                    <span
                      data-pro-forma={mark.label}
                      title={`Pro forma ${mark.label}`}
                      className="absolute top-1/2 size-2.5 -translate-1/2 rounded-full border border-text-primary bg-surface-card"
                      style={{ left: share(at(mark.value)) }}
                    />
                  )}
                </BarRow>
              )}
              {distance && <span className="text-caption text-text-secondary">{distance}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/**
 * Few cases across a few measures: one panel a measure, every case a bar on that measure's own
 * scale from zero. Register order fixes case markers, and the control is named in words.
 */
function SmallMultiples({
  label,
  cases,
  panels,
  levels,
}: {
  label: string;
  levels: readonly DownsideReference[];
  cases: readonly ChartCase[];
  panels: readonly MultiplePanel[];
}) {
  const descriptionId = useId();
  const reading = panels
    .map(
      (panel) =>
        `${measureName(panel.measure)}: ${panel.bars
          .map((bar, at) => {
            const item = cases[at];
            if (bar.value === null) return `${item?.name ?? ""} missing`;
            const distance = nearestReference(
              bar.value,
              referencesFor(panel.measure, levels),
              panel.measure,
            );
            const figure = formatMeasure(panel.measure, bar.text, "inline");
            const mark = proFormaMark(panel.measure, bar.text);
            const name =
              item?.role === "control" && !/control/i.test(item.name)
                ? `${item.name} (control)`
                : (item?.name ?? "");
            return [`${name} ${figure}`, distance, mark && `separate pro forma ${mark.label}`]
              .filter(Boolean)
              .join(" · ");
          })
          .join(", ")}`,
    )
    .join(". ");
  const designations = cases
    .flatMap(({ name, designation }) => (designation ? [`${name}: ${designation}`] : []))
    .join(". ");
  return (
    <div
      role="img"
      aria-label={closed(`${label}. ${reading}`)}
      aria-describedby={designations ? descriptionId : undefined}
      className="@container min-w-0"
    >
      {designations && (
        <span id={descriptionId} hidden>
          {closed(designations)}
        </span>
      )}
      <div
        aria-hidden="true"
        className="grid grid-cols-1 gap-x-6 gap-y-5 @lg:grid-cols-2 @3xl:grid-cols-3"
      >
        {panels.map((panel) => (
          <PanelRows key={panel.measure} panel={panel} cases={cases} levels={levels} />
        ))}
      </div>
    </div>
  );
}

type View = NonNullable<ReturnType<typeof downsideView>>;
type Case = View["cases"][number];

export const measureName = (measure: string) =>
  measure.replace(
    /\(([A-Z]{3}) millions?\)$/,
    (_, code: string) => `(${unitLabel(`${code} millions`)})`,
  );

/** Format the written magnitude only after checking its unit and any rounded companion. */
function formatMeasure(measure: string, cell: string, context: "table" | "inline") {
  const value = position(measure, cell);
  if (value === null) return "–";
  const unit =
    /\(([A-Z]{3} millions?)\)$/u.exec(measure)?.[1] ??
    (isFractionMeasure(measure) ||
    (!/\((?:x|%)\)$/u.test(measure) && fractionWithPercent(cell) !== null)
      ? "fraction"
      : /\(%\)$/u.test(measure)
        ? "%"
        : "x");
  const written = (cell.split(/;| \(/u)[0] ?? cell).trim().replace(/\s*[x%]$/iu, "");
  return displayNumber(readDecimal(written) ? written : String(value), unit, context);
}

const NULL_WORD = /^(?:not meaningful\b|n\.m\.?(?:\s|[\u2014\u2013:;,(/-]|$))/iu;

/** A dash; when the module wrote a null word with its reason, those words stay beside it. */
function MissingNote({ written }: { written: string }) {
  const note = NULL_WORD.test(written.trim()) ? readerCell(written) : "";
  return (
    <>
      <MissingMark />
      {note && <span className="ml-2 text-caption text-text-secondary">{note}</span>}
    </>
  );
}

/** Measures share their own axis. Missing cases leave a dash and never produce a bar. */
function casePanels(matrix: Table, cases: readonly Case[]) {
  const columns = cases.map(({ id }) => matrix.headers.indexOf(id));
  const measures = matrix.rows.map(({ cells }) => cells[0] ?? "");
  if (!distinct(measures)) return [];
  return matrix.rows.flatMap(({ cells }) => {
    const measure = cells[0] ?? "";
    if (containsReference(measure)) return [];
    const bars = columns.map((at) => ({
      text: readerCell(cells[at] ?? ""),
      value: position(measure, cells[at] ?? ""),
    }));
    return bars.some(({ value }) => value !== null) ? [{ measure, bars }] : [];
  });
}

const SCENARIO_METRICS: readonly [string, RegExp][] = [
  ["Net leverage", /^(?:net leverage|net debt \/ EBITDA)(?: \(x\))?$/iu],
  [
    "Cover",
    /^(?:(?:all-in|interest|(?:net )?cash[- ]interest) cover(?:age)?|EBITDA \/ (?:net )?cash interest)(?: \(x\))?$/iu,
  ],
  ["FCF / debt", /^FCF \/ debt(?:, fraction| \(fraction\)| \(%\))?$/iu],
];

function ScenarioTable({ data, href }: { data: View; href: (line: number) => string }) {
  const { matrix, cases, registerLine, designations } = data;
  const columns = cases.map(({ id }) => matrix.headers.indexOf(id));
  const rows = [
    {
      label: "Assumptions",
      basis: undefined,
      line: registerLine,
      cells: cases.map(({ decline, interest, scheduled }) => {
        const clause = scheduledWords(scheduled, interest, (text) =>
          displayNumber(text.split(" ")[0], "fraction", "table"),
        );
        return (
          <>
            <span className="block">
              EBITDA decline {displayNumber(decline.split(" ")[0], "fraction", "table")}
            </span>
            <span className="block">
              Cash-interest increase {displayNumber(interest.split(" ")[0], "fraction", "table")}
            </span>
            {clause && <span className="block">{clause}</span>}
          </>
        );
      }),
    },
    {
      label: "Basis · confidence",
      basis: undefined,
      line: registerLine,
      cells: cases.map(
        ({ category, confidence }) =>
          readerCell([category, confidence].filter(Boolean).join(" · ")) || <MissingMark />,
      ),
    },
    ...SCENARIO_METRICS.map(([label, pattern]) => {
      const matching = matrix.rows.filter(({ cells }) => pattern.test(cells[0] ?? ""));
      const row = matching.length === 1 ? matching[0] : undefined;
      const measure = row?.cells[0] ?? "";
      const basisOf = (name: string) => readerCell(name.replace(/ \(x\)$/u, ""));
      // Several matching measures are recorded figures, not missing ones: the row says why it is empty.
      const unchosen =
        matching.length > 1 &&
        `${String(matching.length)} measures recorded, not chosen between: ${matching
          .map(({ cells }) => basisOf(cells[0] ?? ""))
          .join("; ")}`;
      const basisText = label === "Cover" ? basisOf(measure) : undefined;
      const basis =
        unchosen ||
        (basisText && !/^(?:interest\s+)?cover(?:age)?$/iu.test(basisText.trim())
          ? basisText
          : undefined);
      return {
        label,
        basis,
        line: row?.line ?? matrix.line,
        cells: columns.map((at) => {
          const cell = row?.cells[at] ?? "";
          const mark = proFormaMark(measure, cell);
          const value = formatMeasure(measure, cell, "table");
          if (value === "–") return <MissingNote written={cell} />;
          return (
            <>
              <span
                className={cx(
                  "font-mono tabular-nums",
                  PLAIN_FIGURE.test(value) && "whitespace-nowrap",
                )}
              >
                {value}
              </span>
              {mark && (
                <span className="ml-2 text-caption whitespace-nowrap text-text-secondary">
                  PF {mark.label}
                </span>
              )}
            </>
          );
        }),
      };
    }),
  ];
  return (
    <div
      role="region"
      aria-label="Scenario comparison"
      // A keyboard user can scroll to every case within the panel.
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="min-w-0 overflow-x-auto rounded-ds-xs outline-focus-ring focus-visible:outline-2"
    >
      <table
        className="w-full table-fixed border-collapse text-small"
        style={{ minWidth: 152 + 86 * cases.length }}
      >
        <caption className="sr-only">Scenario comparison</caption>
        <thead>
          <tr className="border-b border-border-control text-left">
            <th
              scope="col"
              className="sticky left-0 z-1 w-[6.75rem] bg-surface-card px-2 py-2 align-top text-text-secondary"
            >
              Measure
            </th>
            {cases.map((item) => {
              const designation = designations.get(item.id);
              return (
                <th
                  key={item.id}
                  scope="col"
                  className="px-2 py-2 align-top font-medium text-text-primary"
                >
                  {caseName(item)
                    .split(/(?<=\/)/u)
                    .map((part, index) => (
                      <Fragment key={index}>
                        {index > 0 && <wbr />}
                        {part}
                      </Fragment>
                    ))}
                  {designation && (
                    <span className="block text-caption font-normal text-text-secondary">
                      {designation}
                    </span>
                  )}
                </th>
              );
            })}
            <th scope="col" className="w-11">
              <span className="sr-only">Source</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ label, basis, cells, line }) => (
            <tr data-trace-item key={label} className="border-b border-border-hairline">
              <th
                scope="row"
                className="sticky left-0 z-1 bg-surface-card px-2 py-2.5 text-left align-top font-medium text-text-secondary"
              >
                {label}
                {basis && (
                  <span className="block text-caption font-normal text-text-tertiary">{basis}</span>
                )}
              </th>
              {cells.map((cell, index) => (
                <td key={cases[index]?.id} className="px-2 py-2.5 align-top text-text-primary">
                  {cell}
                </td>
              ))}
              <td className="align-middle">
                {line !== undefined && (
                  <PublishedSource
                    href={href(line)}
                    name={label}
                    linkLabel={`Source for ${label}`}
                    context={{ heading: label, statement: "", details: [], showWrittenRows: true }}
                  >
                    View source
                  </PublishedSource>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const RESULTS_NAME = "Stressed flows and credit metrics";
const TITLE = "Downside scenarios";

/** CP-2A's scenario comparison: every case on each stressed measure, the control marked. */
export function DownsideTile({
  data,
  href,
  span,
  levels = [],
  caseGap,
}: {
  levels?: readonly DownsideReference[];
  data: View;
  href: (line: number) => string;
  span: 4 | 6 | 8 | 12;
  caseGap?: ReactNode;
}) {
  const { matrix, control, cases, designations } = data;
  // The chart draws display figures, so its pane keeps every result as the handoff wrote it (D-18).
  const trace = (
    <PublishedSource
      href={href(matrix.line)}
      name={RESULTS_NAME}
      linkLabel={`Source for ${RESULTS_NAME}`}
      context={{ heading: RESULTS_NAME, statement: "", details: [], showWrittenRows: true }}
    >
      View source
    </PublishedSource>
  );
  if (!control)
    return (
      <LeadFigure
        span={span}
        label={TITLE}
        title={TITLE}
        trace={trace}
        className="wrap-anywhere"
        figure={
          caseGap ?? (
            <CompactGap>
              This page could not read a unique control and named cases for these results.
            </CompactGap>
          )
        }
        table={writtenTable(sourceOf(matrix), href)}
      />
    );
  const placed = casePanels(matrix, cases);
  const roles = cases.map((item) => {
    const role: CaseRole = item.id === control.id ? "control" : "other";
    return { name: caseName(item), role, designation: designations.get(item.id) };
  });
  const keyed = roles.map(({ name, role, designation }, index) => {
    const { shape, tone } = caseStyle(index);
    const series = role === "control" && !/control/i.test(name) ? `${name} (control)` : name;
    const text = designation ? `${name} · ${designation}` : series;
    return { kind: shape, tone, text };
  });
  return (
    <LeadTile span={span} label={TITLE} title={TITLE} className="w-full self-start wrap-anywhere">
      <ScenarioTable data={data} href={href} />
      {placed.length > 0 ? (
        <div data-trace-item className="grid gap-3 border-t border-border-subtle pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-small font-medium text-text-primary">{RESULTS_NAME}</h4>
            {trace}
          </div>
          <Legend items={keyed} />
          {levels
            .flatMap((level) => {
              const on = placed.find(({ measure }) => referencesFor(measure, [level]).length);
              return on ? [{ level, measure: on.measure }] : [];
            })
            .map(({ level, measure }) => (
              <div key={level.line} className="flex min-w-0 items-center gap-2 text-caption">
                <span
                  aria-hidden="true"
                  className="w-4 flex-none border-t border-dashed border-text-secondary"
                />
                <span>{referenceCaption(level, measure)}</span>
                <Trace href={href(level.line)} name={level.label} />
              </div>
            ))}
          <SmallMultiples label={RESULTS_NAME} cases={roles} panels={placed} levels={levels} />
        </div>
      ) : (
        <CompactGap>
          This page could not place any measure of these results on one stated basis.
        </CompactGap>
      )}
    </LeadTile>
  );
}

export function Downside({ data, href }: { data: View; href: (line: number) => string }) {
  return (
    <Bento>
      <DownsideTile data={data} href={href} span={12} />
    </Bento>
  );
}
