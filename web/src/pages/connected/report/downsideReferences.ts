import { exactDifference } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { containsReference, type OutputEntry, type Table } from "../publishedReport";
import { namedTable } from "../reportView";
import { amount } from "../visuals/visualData";

type Metric = "gross" | "net" | "coverage" | "net-cover" | "all-in" | "fcf" | "fcf-debt";
export type DownsideReference = {
  metric: Metric;
  label: string;
  exact: string;
  value: number;
  line: number;
};

function metricOf(text: string): Metric | undefined {
  const label = text.toLowerCase().replace(/[-‐‑–]/gu, " ");
  if (/^(?:(?:gross|total) leverage|total debt\s*\/\s*ebitda)\b/u.test(label)) return "gross";
  if (/^(?:net leverage|net debt\s*\/\s*ebitda)\b/u.test(label)) return "net";
  if (/\ball in (?:interest )?(?:cover|coverage)\b/u.test(label)) return "all-in";
  if (/\bnet (?:cash )?interest\b|^net (?:cover|coverage)\b/u.test(label)) return "net-cover";
  if (
    /^(?:interest cover(?:age)?|ebitda\s*(?:\/|equals)\s*(?:cash )?interest|ebitda no longer covers cash interest)\b/u.test(
      label,
    )
  )
    return "coverage";
  if (/^(?:(?:stressed )?fcf|free cash flow)\b/u.test(label))
    return /\/\s*debt\b|\bto debt\b/u.test(label) ? "fcf-debt" : "fcf";
  return undefined;
}

const MULTIPLE = /(?<![\w.])([−-]?\d+(?:\.\d+)?)\s*x\b/giu;
const ZERO_FCF = /^(?:FCF|Free cash flow) (?:zero|reaches zero|at or below zero)$/iu;
const COVER_FLOOR =
  /^EBITDA (?:equals (?:net )?(?:cash )?interest|no longer covers cash interest)$/iu;

function readLevel(label: string, level: string, metric: Metric) {
  if (metric === "fcf" || metric === "fcf-debt") {
    if (!ZERO_FCF.test(label)) return undefined;
    // Zero has the same value in any published currency. Other cash levels need a bound currency.
    return !level || amount(level) === 0 || /^0(?:\.0+)?(?: (?:[A-Z]{3} )?millions?)?$/u.test(level)
      ? "0"
      : undefined;
  }
  const stated = [...label.matchAll(MULTIPLE)];
  if (stated.length > 1) return undefined;
  const written = /^(\d+(?:\.\d+)?)(?:\s*x)?$/iu.exec(level)?.[1];
  const caption = stated[0]?.[1];
  if (caption && /^[−-]/u.test(caption)) return undefined;
  if (level && (written === undefined || (caption && Number(written) !== Number(caption))))
    return undefined;
  return written ?? caption ?? (COVER_FLOOR.test(label) ? "1" : undefined);
}

function referenceTable(
  entry: OutputEntry,
): { table: Table; condition: string; level?: string } | undefined {
  const register = namedTable(entry, "T2B.6 Break-point register", ["Test", "Level"]);
  if (register) return { table: register, condition: "Test", level: "Level" };
  for (const [heading, condition] of [
    ["T2DS.6 Break-point definitions", "Break"],
    ["T2DS.6 Break points in order of increasing EBITDA decline", "Condition at equality"],
    ["T2DS.6 Break points", "Break"],
    ["Break points", "Condition"],
  ] as const) {
    const table = namedTable(entry, heading, [condition]);
    if (table) return { table, condition };
  }
  return undefined;
}

/** CP-2A's levels on their stated metric basis. An EBITDA decline at equality is a separate figure. */
export function downsideReferences(entry: OutputEntry): DownsideReference[] {
  const selected = referenceTable(entry);
  if (!selected) return [];
  const { table, condition, level } = selected;
  if (table.headers.filter((header) => header === condition).length !== 1) return [];
  if (level && table.headers.filter((header) => header === level).length !== 1) return [];
  const conditionColumn = table.headers.indexOf(condition);
  const levelColumn = level ? table.headers.indexOf(level) : -1;
  return table.rows.flatMap(({ cells, line }) => {
    const label = (cells[conditionColumn] ?? "").trim();
    const metric = metricOf(label);
    if (!metric || containsReference(label)) return [];
    const exact = readLevel(label, (cells[levelColumn] ?? "").trim(), metric);
    const value = Number(exact);
    return exact !== undefined && Number.isFinite(value)
      ? [{ metric, label, exact, value, line: Number.isFinite(line) ? line : table.line }]
      : [];
  });
}

export function referencesFor(measure: string, levels: readonly DownsideReference[]) {
  const metric = metricOf(measure);
  return levels.filter((level) => level.metric === metric);
}

/** A fraction can be drawn as percent only where the measure declares that unit. */
export const isFractionMeasure = (measure: string) =>
  /(?:,\s*fraction|\(fraction\))$/iu.test(measure.trim());

/**
 * The unit a level and a distance are drawn in on `measure`: a cash measure's own money, fraction
 * or percentage (none where it states none), a multiple for every other metric.
 */
function distanceUnit(metric: Metric, measure: string) {
  if (metric !== "fcf" && metric !== "fcf-debt") return "x";
  const written = /\(([^()]+)\)$/u.exec(measure.trim())?.[1] ?? "";
  if (isFractionMeasure(measure)) return "fraction";
  return moneyCode(written) || written === "%" ? written : "";
}

export function levelLabel(level: DownsideReference, measure: string) {
  const value = displayNumber(level.exact, distanceUnit(level.metric, measure), "inline");
  const kind = /\bwatch\b/iu.test(level.label)
    ? " watch"
    : /\bcovenant\b/iu.test(level.label) && !/\bnot (?:a )?covenant\b/iu.test(level.label)
      ? " covenant"
      : "";
  return `${value}${kind}`;
}

export function referenceCaption(level: DownsideReference, measure: string) {
  return level.label.match(MULTIPLE)
    ? level.label
    : `${level.label} · ${levelLabel(level, measure)}`;
}

export function nearestReference(
  value: number,
  levels: readonly DownsideReference[],
  measure: string,
) {
  const nearest = levels.reduce<DownsideReference | undefined>(
    (best, one) =>
      !best || Math.abs(value - one.value) < Math.abs(value - best.value) ? one : best,
    undefined,
  );
  if (!nearest) return "";
  const delta = exactDifference(
    String(Math.max(value, nearest.value)),
    String(Math.min(value, nearest.value)),
  );
  if (delta === null) return "";
  const level = levelLabel(nearest, measure);
  if (value === nearest.value) return `at ${level}`;
  const unit = distanceUnit(nearest.metric, measure);
  const distance = displayNumber(delta, unit, "inline");
  if (value > nearest.value) return `+${distance} over ${level}`;
  // A cash distance takes the minus sign its figure beside it takes (spec 1.2, A-1).
  return `${unit === "x" ? "−" : "–"}${distance} below ${level}`;
}

export function reachedReference(value: number, levels: readonly DownsideReference[]) {
  return levels.some(({ metric, value: level }) =>
    metric === "gross" || metric === "net" ? value >= level : value <= level,
  );
}

/** A separately stated pro forma multiple in the same cell. */
export function proFormaMark(measure: string, text: string) {
  const metric = metricOf(measure);
  if (metric !== "gross" && metric !== "net") return undefined;
  const matches = [...text.matchAll(/\b(?:pro forma|PF)\s+(-?\d+(?:\.\d+)?x)\b/giu)];
  const label = matches.length === 1 ? matches[0]?.[1] : undefined;
  const value = amount(label ?? "", "x");
  return label && value !== null ? { label, value } : undefined;
}
