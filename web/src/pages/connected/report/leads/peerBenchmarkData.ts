import { writtenUnit, type OutputEntry } from "../../publishedReport";
import { reasonText, safeText as safe } from "./kit/reader";
import { difference, readCell, signOf } from "./kit/numbers";
import { allTables } from "./kit/tables";

/** The two range tables the launcher asks CP-1C for (cpos_launch_tables.py `_peer_range`). Note the em dash. */
export const PEER_HEADINGS = {
  percent: "Chart data: peer range — percent metrics",
  multiples: "Chart data: peer range — multiples",
} as const;
type PeerKind = keyof typeof PEER_HEADINGS;

/** A heading with every dash alike and spaces collapsed: a hyphen for the em dash still names the table. */
const headingKey = (heading: string) =>
  heading
    .replace(/[\u2010-\u2015\u2212-]+/g, "-")
    .replace(/\s*-\s*/g, " - ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();

const REQUIRED = [
  "Metric",
  "Issuer",
  "Peer low",
  "Peer median",
  "Peer high",
  "Peer count",
  "Reporting unit",
] as const;

/**
 * One stated value: a plain number (an accounting negative `(2.0)` is a number; `written` is the
 * cell as the module wrote it), the module's own reason for not stating it, or the module's words
 * where a number belongs (`n.m.`), drawn as written.
 */
export type Value =
  | { kind: "number"; text: string; value: number; written?: string }
  | { kind: "gap"; text: string; reason: string }
  | { kind: "words"; text: string };

export function valueOf(cell: string): Value {
  const reading = readCell(cell);
  if (reading.kind === "number") return reading;
  if (reading.kind === "gap") return { ...reading, reason: reasonText(reading.reason) };
  return { kind: "words", text: safe(reading.text) };
}

/** A stated number as the module wrote it, a gap's reason, or the module's words: what the page draws for it. */
export const shown = (value: Value) =>
  value.kind === "number"
    ? (value.written ?? value.text)
    : value.kind === "gap"
      ? value.reason
      : value.text;

type Count =
  { kind: "number"; value: number; text: string } | { kind: "gap"; reason: string; text: string };

function countOf(cell: string): Count {
  const text = cell.trim();
  if (/^\d+$/.test(text)) return { kind: "number", value: Number(text), text };
  const reading = readCell(cell);
  return {
    kind: "gap",
    text,
    reason:
      reading.kind === "gap"
        ? safe(reading.reason)
        : `This page could not read “${safe(text)}” as a whole number of peers`,
  };
}

/** The text closed by one full stop: one the module already wrote ("n.m.", "no peers.") is not doubled. */
export const end = (text: string) => (text.endsWith(".") ? text : `${text}.`);

/** What can be drawn for one metric. */
type Drawing =
  /** The band is stated; the median and the issuer are drawn where stated. */
  | {
      kind: "strip";
      low: number;
      high: number;
      median: number | null;
      issuer: number | null;
    }
  /** Strictly one stated peer exists from numeric CP-1C tables: directional 2-dot comparison (no cohort range). */
  | {
      kind: "pair";
      issuer: number;
      peer: number;
      peerText: string;
      peerWritten?: string;
      peerName: string;
    }
  /** The band is not stated: only the labelled gap row. */
  | { kind: "gap" }
  /** The stated values contradict each other: no strip. */
  | { kind: "conflict"; message: string };

export type PeerRow = {
  metric: string;
  unit: string;
  line: number;
  issuer: Value;
  low: Value;
  median: Value;
  high: Value;
  count: Count;
  basis: string | null;
  drawing: Drawing;
  /** The reasons a value is missing, in the handoff's words, for the notes beneath the figure. */
  notes: string[];
};

/** `a <= b`, exact over the stated texts. */
const atMost = (a: string, b: string) => (signOf(difference(b, a)) ?? -1) >= 0;

const METRIC_ALIASES: Record<string, string> = {
  "rev growth": "revenue growth",
  "total lev": "total leverage",
  "total debt ebitda": "total leverage",
  "total debt / ebitda": "total leverage",
  "net lev": "net leverage",
  "net debt ebitda": "net leverage",
  "net debt / ebitda": "net leverage",
  "sr sec lev": "senior secured leverage",
  "int coverage": "interest coverage",
  "interest cover": "interest coverage",
  "adj int coverage": "adjusted interest coverage",
  "capex rev": "capex / revenue",
  "capex revenue": "capex / revenue",
  "capex ebitda": "capex / ebitda",
  "wc rev": "wc / revenue",
  "wc revenue": "wc / revenue",
  "ffo debt": "ffo / debt",
  "ffo / debt": "ffo / debt",
  "ev rev": "ev / revenue",
  "ev ebitda": "ev / ebitda",
};

function normMetric(name: string) {
  const cleaned = name
    .toLowerCase()
    .replace(/[^a-z0-9/%]+/g, " ")
    .replace(/\s*\/\s*/g, " / ")
    .trim();
  return METRIC_ALIASES[cleaned] ?? cleaned;
}

function numericPeerValue(raw: string, unit: string) {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const pct = /^(.*)%\s*$/.exec(trimmed);
  const mult = /^(.*)x\s*$/i.exec(trimmed);
  const targetUnit = unit.trim();
  if (pct && !/^(?:%|percent|percentage)$/i.test(targetUnit)) return null;
  if (mult && !/^x$/i.test(targetUnit)) return null;
  const cleaned = pct ? (pct[1] ?? "").trim() : mult ? (mult[1] ?? "").trim() : trimmed;
  const value = valueOf(cleaned);
  if (value.kind !== "number") return null;
  return pct || mult ? { ...value, written: value.written ?? value.text } : value;
}

const EXCLUDED_COMP_STATUS = /^(?:excluded|not comparable)\b/i;
const BORROWER_ENTITY = /\((?:borrower|issuer)\)/i;

function entityRoles(entry: OutputEntry) {
  const tables = allTables(entry);
  const universe = tables.find(
    ({ heading, table }) =>
      /^(?:T4\.1\b|Peer universe register)/i.test(heading.trim()) ||
      table.tableId?.toLowerCase() === "t4.1",
  )?.table;
  const excluded = new Set<string>(["borrower", "issuer"]);
  const included = new Set<string>();
  if (!universe) return { excluded, included };
  const entityAt = universe.headers.indexOf("Entity Name");
  const catAt = universe.headers.indexOf("Peer Category Label");
  const useAt = universe.headers.indexOf("Usable For");
  if (entityAt < 0) return { excluded, included };
  for (const row of universe.rows) {
    const name = safe(row.cells[entityAt] ?? "").toLowerCase();
    if (!name) continue;
    const cat = (catAt >= 0 ? row.cells[catAt] : "")?.trim() ?? "";
    const usable = (useAt >= 0 ? row.cells[useAt] : "")?.trim() ?? "";
    if (/^(?:borrower\/issuer|excluded\/not comparable)$/i.test(cat) || /^none$/i.test(usable)) {
      excluded.add(name);
    } else {
      included.add(name);
    }
  }
  return { excluded, included };
}

const SKIP_BENCH_COL = new Set([
  "entity",
  "period",
  "currency",
  "calc status",
  "comp status",
  "metric def",
  "source",
  "mkt cap date",
]);

type SinglePeerHit = {
  peerName: string;
  value: Extract<Value, { kind: "number" }>;
};

type PeerRoles = { excluded: ReadonlySet<string>; included: ReadonlySet<string> };

function singlePeerFromTables(
  entry: OutputEntry,
  metric: string,
  unit: string,
  roles: PeerRoles,
): SinglePeerHit | null {
  const target = normMetric(metric);
  if (!target) return null;
  const tables = allTables(entry);
  const allowed = (name: string) => {
    const key = name.toLowerCase();
    if (roles.excluded.has(key)) return false;
    return roles.included.size === 0 || roles.included.has(key);
  };

  const usablePeer = (peerName: string, compStatus: string) =>
    Boolean(peerName) &&
    allowed(peerName) &&
    !BORROWER_ENTITY.test(peerName) &&
    !EXCLUDED_COMP_STATUS.test(compStatus);

  // 1. T4.2 Metric Alignment Register (`Metric | ... | Peer Entity | Peer Value | ...`)
  const alignment = tables.find(
    ({ heading, table }) =>
      (/^(?:T4\.2\b|Metric Alignment)/i.test(heading.trim()) ||
        table.tableId?.toLowerCase() === "t4.2") &&
      ["Metric", "Peer Entity", "Peer Value"].every((h) => table.headers.includes(h)),
  )?.table;
  if (alignment) {
    const mAt = alignment.headers.indexOf("Metric");
    const eAt = alignment.headers.indexOf("Peer Entity");
    const vAt = alignment.headers.indexOf("Peer Value");
    const cAt = alignment.headers.findIndex((h) =>
      /^comparability status$|^comp status$/i.test(h.trim()),
    );
    const hits = new Map<string, SinglePeerHit>();
    for (const row of alignment.rows) {
      if (normMetric(row.cells[mAt] ?? "") !== target) continue;
      const peerName = safe(row.cells[eAt] ?? "");
      const compStatus = (cAt >= 0 ? row.cells[cAt] : "")?.trim() ?? "";
      if (!usablePeer(peerName, compStatus)) continue;
      const parsed = numericPeerValue(row.cells[vAt] ?? "", unit);
      if (!parsed) continue;
      const key = peerName.toLowerCase();
      if (hits.has(key) && hits.get(key)?.value.value !== parsed.value) return null;
      hits.set(key, { peerName, value: parsed });
    }
    if (hits.size === 1) return [...hits.values()][0] ?? null;
    if (hits.size > 1) return null;
  }

  // 2. T4.3 / T4.4 / T4.5 / T4.8 numeric benchmark tables (`Entity | ...metric columns...`)
  const benchHits = new Map<string, SinglePeerHit>();
  for (const { heading, table } of tables) {
    const isPeerBench =
      /^(?:T4\.[3458]\b|Operating Benchmark|Cash Flow & Capital|Credit Metric Benchmark|Public Trading Comps)/i.test(
        heading.trim(),
      ) || /^t4\.[3458]$/i.test(table.tableId?.trim() ?? "");
    if (!isPeerBench) continue;
    const entityAt = table.headers.indexOf("Entity");
    const compAt = table.headers.indexOf("Comp Status");
    if (entityAt < 0) continue;
    const colAt = table.headers.findIndex(
      (header, at) =>
        at !== entityAt &&
        !SKIP_BENCH_COL.has(header.trim().toLowerCase()) &&
        normMetric(header) === target,
    );
    if (colAt < 0) continue;
    for (const row of table.rows) {
      const peerName = safe(row.cells[entityAt] ?? "");
      const compStatus = (compAt >= 0 ? row.cells[compAt] : "")?.trim() ?? "";
      if (!usablePeer(peerName, compStatus)) continue;
      const parsed = numericPeerValue(row.cells[colAt] ?? "", unit);
      if (!parsed) continue;
      const key = peerName.toLowerCase();
      if (benchHits.has(key) && benchHits.get(key)?.value.value !== parsed.value) return null;
      benchHits.set(key, { peerName, value: parsed });
    }
  }
  return benchHits.size === 1 ? ([...benchHits.values()][0] ?? null) : null;
}

function drawingOf(
  row: Omit<PeerRow, "drawing" | "notes">,
  singlePeer: SinglePeerHit | null,
): Drawing {
  const { low, median, high, issuer, count } = row;
  if (low.kind !== "number" || high.kind !== "number") {
    if (count.kind === "number" && count.value === 1 && issuer.kind === "number" && singlePeer) {
      return {
        kind: "pair",
        issuer: issuer.value,
        peer: singlePeer.value.value,
        peerText: singlePeer.value.text,
        ...(singlePeer.value.written !== undefined
          ? { peerWritten: singlePeer.value.written }
          : {}),
        peerName: singlePeer.peerName,
      };
    }
    return { kind: "gap" };
  }
  if (!atMost(low.text, high.text))
    return {
      kind: "conflict",
      message: `Peer low ${low.text} is above peer high ${high.text}`,
    };
  if (
    median.kind === "number" &&
    !(atMost(low.text, median.text) && atMost(median.text, high.text))
  )
    return {
      kind: "conflict",
      message: `Peer median ${median.text} is outside the range ${low.text} to ${high.text}`,
    };
  return {
    kind: "strip",
    low: low.value,
    high: high.value,
    median: median.kind === "number" ? median.value : null,
    issuer: issuer.kind === "number" ? issuer.value : null,
  };
}

/**
 * What the figure leaves unsaid, once each: a missing median and a missing peer count, each with
 * the module's reason. A missing issuer or band is written in its own slot on the strip, and values
 * that contradict each other are said on the row.
 */
function notesOf(row: Omit<PeerRow, "drawing" | "notes">, drawing: Drawing) {
  const notes: string[] = [];
  if (drawing.kind === "strip" && row.median.kind !== "number")
    notes.push(end(`${row.metric}, peer median: ${shown(row.median)}`));
  if (row.count.kind === "gap") notes.push(end(`${row.metric}, peer count: ${row.count.reason}`));
  return notes;
}

/**
 * The words in a row's gap slot, each distinct reason once: "Peer range: only two peers reported it"
 * when low, median and high give one reason, else each reason with the values it covers.
 */
export function bandGapText(row: PeerRow) {
  const named = (
    [
      ["Peer low", row.low],
      ["Peer median", row.median],
      ["Peer high", row.high],
    ] as const
  ).filter(([, value]) => value.kind !== "number");
  const groups = new Map<string, string[]>();
  for (const [label, value] of named)
    groups.set(shown(value), [...(groups.get(shown(value)) ?? []), label]);
  const all = named.length === 3 && groups.size === 1;
  return [...groups.entries()]
    .map(([reason, labels]) => `${all ? "Peer range" : labels.join(", ")}: ${reason}`)
    .join("; ");
}

export type PeerGroup = { unit: string; rows: PeerRow[] };
export type PeerTable = {
  kind: PeerKind;
  /** The section heading the table is under, which the store publishes as the chart's title. */
  heading: string;
  line: number;
  groups: PeerGroup[];
  rows: PeerRow[];
};

export type PeerRead = {
  /** The range tables that could be read; empty in the usual state (blocked at the peer-data gate). */
  tables: PeerTable[];
  /** Why a range table is not drawn, in words, one per table. */
  gaps: string[];
  /** A table with an "Outlier" column exists: its drawing is left to Evidence. */
  outliers: boolean;
};

function readRows(
  entry: OutputEntry,
  roles: PeerRoles,
  headers: string[],
  rows: { cells: string[]; line: number }[],
) {
  const at = (name: string) => headers.indexOf(name);
  const basisAt = headers.indexOf("Basis and limitation");
  return rows.map(({ cells, line }): PeerRow => {
    const cell = (name: string) => cells[at(name)] ?? "";
    const base = {
      metric: safe(cell("Metric")),
      unit: cell("Reporting unit").trim(),
      line,
      issuer: valueOf(cell("Issuer")),
      low: valueOf(cell("Peer low")),
      median: valueOf(cell("Peer median")),
      high: valueOf(cell("Peer high")),
      count: countOf(cell("Peer count")),
      basis: basisAt < 0 || !(cells[basisAt] ?? "").trim() ? null : safe(cells[basisAt] ?? ""),
    };
    const singlePeer =
      base.count.kind === "number" &&
      base.count.value === 1 &&
      base.issuer.kind === "number" &&
      (base.low.kind !== "number" || base.high.kind !== "number")
        ? singlePeerFromTables(entry, base.metric, base.unit, roles)
        : null;
    const drawing = drawingOf(base, singlePeer);
    return { ...base, drawing, notes: notesOf(base, drawing) };
  });
}

/** Rows sharing a stated unit share one axis; a row with no stated unit has an axis of its own. */
function groupByUnit(rows: PeerRow[]): PeerGroup[] {
  const groups = new Map<string, PeerGroup>();
  rows.forEach((row, at) => {
    const key = row.unit || `unit-not-stated-${String(at)}`;
    const group = groups.get(key) ?? { unit: row.unit, rows: [] };
    group.rows.push(row);
    groups.set(key, group);
  });
  return [...groups.values()];
}

/** The peer range tables of a CP-1C handoff, or why one is not drawn. */
export function readPeerBenchmark(entry: OutputEntry): PeerRead {
  const tables = allTables(entry);
  const roles = entityRoles(entry);
  const read: PeerRead = {
    tables: [],
    gaps: [],
    outliers: tables.some(({ table }) => table.headers.some((header) => /outlier/i.test(header))),
  };
  let absent = 0;
  const names = { percent: "percent metrics", multiples: "multiples" } as const;
  for (const kind of ["percent", "multiples"] as const) {
    const found = tables.filter(
      ({ heading }) => headingKey(heading) === headingKey(PEER_HEADINGS[kind]),
    );
    const [one] = found;
    if (found.length > 1) {
      read.gaps.push(
        `This page could not read the peer range for ${names[kind]} because it appears more than once.`,
      );
    } else if (!one) {
      absent += 1;
      read.gaps.push(`This page could not read the peer range for ${names[kind]}.`);
    } else {
      const missing = REQUIRED.filter((name) => !one.table.headers.includes(name));
      if (missing.length)
        read.gaps.push(
          `This page could not read the peer range for ${names[kind]} because the table is not in a shape this page reads.`,
        );
      else if (!one.table.rows.length)
        read.gaps.push(`This page could not read a row of the peer range for ${names[kind]}.`);
      else {
        const rows = readRows(entry, roles, one.table.headers, one.table.rows);
        read.tables.push({
          kind,
          heading: one.heading,
          line: one.table.line,
          groups: groupByUnit(rows),
          rows,
        });
      }
    }
  }
  // Neither range table, under either heading: one plain statement of that.
  if (!read.tables.length && absent === read.gaps.length)
    read.gaps = ["This page could not read a peer range table."];
  return read;
}

/** A figure with its unit as the module states it: `%` and `x` attach, any other unit follows. */
export function withUnit(text: string, unit: string) {
  const tidy = text.replace(/^-/, "−");
  if (!unit) return tidy;
  return /^[%x]$/i.test(unit) ? `${tidy}${unit}` : writtenUnit(tidy, safe(unit));
}

/** The chart title the store publishes for a `Chart data:` heading ("Peer range — multiples"), or null. */
export function chartTitleOf(heading: string) {
  if (!heading.startsWith("Chart data: ")) return null;
  const name = heading.slice("Chart data: ".length).trim();
  return name.charAt(0).toUpperCase() + name.slice(1);
}
