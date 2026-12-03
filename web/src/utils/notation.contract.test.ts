// L-S1d (C-P3, the notation remainder): the controller's answer key. The implementer does not edit it.
//
// Spec 2026-11-30-redo-redesign.md §1.1 (period labels) and §1.2 (numbers: money units as symbols,
// "not stated" as "–", minus as an en dash) apply through the frozen helpers only: `displayNumber`,
// `periodLabel`, `basisTag` and `moneyNotation`. A file in the list below that formats a number,
// a period or a money unit by hand fails here. There is no allowlist: a hit that is not display
// (a CSS width, an axis tick) is reported to the controller, who decides; it is never exempted here.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// The list comes from S1d-scope.md (.superpowers/sdd/design-grill-s1/): files under web/src that
// 03-plan §5 gives to no session, that no other session's branch changes, and that draw a
// module-written number, period or money unit outside Evidence and the trace drawer.
const FILES = [
  "pages/connected/HeadlineFigures.tsx",
  "pages/connected/export/ReportExportPreview.tsx",
  "pages/connected/export/purposeReport.tsx",
  "pages/connected/publishedReport.ts",
  "pages/connected/reportView.ts",
  "pages/connected/signal.ts",
  "pages/connected/report/BreakPoints.tsx",
  "pages/connected/report/Changes.tsx",
  "pages/connected/report/Downside.tsx",
  "pages/connected/report/ForecastAssumptions.tsx",
  "pages/connected/report/ForecastCash.tsx",
  "pages/connected/report/ForecastPlanningGrid.tsx",
  "pages/connected/report/History.tsx",
  "pages/connected/report/IdentityBand.tsx",
  "pages/connected/report/IssuerFrontPage.tsx",
  "pages/connected/report/ModuleRecords.tsx",
  "pages/connected/report/ModuleStats.tsx",
  "pages/connected/report/ModuleTable.tsx",
  "pages/connected/report/YearChange.tsx",
  "pages/connected/report/changes/MaturityPair.tsx",
  "pages/connected/report/changes/PassageTile.tsx",
  "pages/connected/report/changes/RunTrajectory.tsx",
  "pages/connected/report/changes/model.ts",
  "pages/connected/report/downsideReferences.ts",
  "pages/connected/report/forecastData.ts",
  "pages/connected/report/forecastDrivers.ts",
  "pages/connected/report/frontPage.ts",
  "pages/connected/report/moduleFrameModel.ts",
  "pages/connected/report/leads/businessCapital.ts",
  "pages/connected/report/leads/businessMix.ts",
  "pages/connected/report/leads/businessStructureData.ts",
  "pages/connected/report/leads/earningsDeltaData.ts",
  "pages/connected/report/leads/earningsQualityData.ts",
  "pages/connected/report/leads/peerBenchmarkData.ts",
  "pages/connected/report/leads/read.ts",
  "pages/connected/report/leads/shortSnapshotData.ts",
  "pages/connected/report/leads/sourceReadinessData.ts",
  "pages/connected/report/leads/foundation/financialSlots.tsx",
  "pages/connected/report/overview/drawnFigures.ts",
  "pages/connected/report/overview/markLayout.ts",
  "pages/connected/report/overview/pathLayout.ts",
  "pages/connected/report/overview/read.ts",
  "pages/connected/report/overview/structureData.ts",
  "pages/connected/visuals/EventAxis.tsx",
  "pages/connected/visuals/EventLane.tsx",
  "pages/connected/visuals/ForecastStatement.tsx",
  "pages/connected/visuals/ForecastTable.tsx",
  "pages/connected/visuals/LegacyForecast.tsx",
  "pages/connected/visuals/charts.tsx",
  "pages/connected/visuals/forecastLenderRows.ts",
  "pages/connected/visuals/forecastWritten.ts",
  "pages/connected/visuals/index.tsx",
  "pages/connected/visuals/visualData.ts",
  "pages/signal/live/libraryBridge.tsx",
] as const;

type Pattern = { name: string; re: RegExp };

const PATTERNS: readonly Pattern[] = [
  { name: "toFixed", re: /\.toFixed\(/ },
  { name: "toPrecision", re: /\.toPrecision\(/ },
  { name: "toLocaleString", re: /\.toLocaleString\(/ },
  { name: "Intl.NumberFormat", re: /\bIntl\.NumberFormat\b/ },
  {
    name: "period label built by hand",
    re: /["']FY ?["']\s*\+|`FY ?\$\{|["']LTM ?["']\s*\+|`LTM ?\$\{|`Q\$\{|\.replace\(\s*\/\^FY|(?<!function )\byearPrefix\(/,
  },
  {
    name: "money unit built by hand",
    re: /`(?:USD|US\$) ?\$\{|["'](?:USD|US\$) ?["']\s*\+|["'`] ?millions?["'`]|\}m`|\+\s*["']m["']/,
  },
  { name: "ASCII hyphen as a minus", re: /`-\$\{|["']-["']\s*\+/ },
  {
    name: "hand-written missing marker",
    re: /(?<![=!])(?:\breturn|\?\?|\|\||\?|:|=>|=)\s*["'`](?:n\/a|n\.a\.|n\.m\.|not stated|—|-)["'`]/i,
  },
];

/** Source with comments blanked, so a line number still points at the file's own line. */
export function withoutComments(source: string) {
  return source
    .replace(/\/\*[\s\S]*?\*\//g, (block) => block.replace(/[^\n]/g, " "))
    .replace(/(^|[\s;{(,])\/\/.*$/gm, "$1");
}

type Hit = { file: string; line: number; pattern: string; text: string; code: string };

/** Every hit: file, line, pattern, matched text, and the code line (comments blanked, trimmed). */
export function hits(file: string, source: string) {
  const found: Hit[] = [];
  withoutComments(source)
    .split("\n")
    .forEach((code, at) => {
      for (const { name, re } of PATTERNS) {
        for (const match of code.matchAll(new RegExp(re.source, `${re.flags}g`))) {
          found.push({
            file,
            line: at + 1,
            pattern: name,
            text: match[0],
            code: code.trim(),
          });
        }
      }
    });
  return found;
}

const show = ({ file, line, pattern, text }: Hit) => `${file}:${String(line)} [${pattern}] ${text}`;

/** Every hit as `file:line [pattern] matched text`. */
export function hand(file: string, source: string) {
  return hits(file, source).map(show);
}

/**
 * A hit that is not display: a CSS length, an internal key or id never drawn, a parse or compare of
 * written text, or axis-tick number formatting. Matched by file, pattern and the exact code line (not
 * its number). Only a controller ruling adds an entry; a stale entry fails below. Axis furniture is
 * exempt for its number formatting only: an ASCII minus on a drawn tick is still a hit.
 */
type Exemption = { file: string; pattern: string; code: string; reason: string };

const D = "web/src/pages/connected/";
const KEY =
  "a written key built from a year and handed to periodLabel, or compared; the drawn text is periodLabel's";
export const NOT_DISPLAY: readonly Exemption[] = [
  {
    file: `${D}report/Downside.tsx`,
    pattern: "toFixed",
    code: "export const share = (at: number) => `${String(Number((at * 100).toFixed(6)))}%`;",
    reason: "CSS `left` length of a mark (style={{ left: share(...) }})",
  },
  {
    file: `${D}report/BreakPoints.tsx`,
    pattern: "hand-written missing marker",
    code: '.map(({ label, text, value }) => `${label} ${value === null ? text || "not stated" : text}`)',
    reason:
      "the ladder's accessible name (role=img aria-label; the list is aria-hidden): words read aloud, not a drawn figure; the drawn cell uses displayNumber(null) (review M3)",
  },
  {
    file: `${D}report/overview/structureData.ts`,
    pattern: "period label built by hand",
    code: "const prefix = yearPrefix(first.label, first.year);",
    reason:
      "a gap slot's written period key, kept in the module's form so it matches its written neighbours and compares by plain equality (§1.1: comparisons of periods unchanged; review M2)",
  },
  {
    file: `${D}visuals/ForecastStatement.tsx`,
    pattern: "period label built by hand",
    code: "period: `FY${String(year)}E`,",
    reason:
      "the made-up column key in written form, compared by plain equality; the drawn message passes it through periodLabel (review M2)",
  },
  {
    file: `${D}report/overview/markLayout.ts`,
    pattern: "toLocaleString",
    code: '`${tick.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}${suffix}`;',
    reason: "axis-tick number formatting (step precision); not a figure a module wrote",
  },
  {
    file: `${D}visuals/LegacyForecast.tsx`,
    pattern: "Intl.NumberFormat",
    code: 'const axisNumber = new Intl.NumberFormat("en-US", { maximumFractionDigits: 6 });',
    reason: "axis-tick number formatting",
  },
  {
    file: `${D}visuals/LegacyForecast.tsx`,
    pattern: "Intl.NumberFormat",
    code: 'const smallAxisNumber = new Intl.NumberFormat("en-US", {',
    reason: "axis-tick number formatting (scientific ticks)",
  },
  {
    file: `${D}visuals/LegacyForecast.tsx`,
    pattern: "toFixed",
    code: "const exact = plainTicks.every(({ value }) => Number(value.toFixed(6)) === value);",
    reason:
      "compares a tick with its own six-decimal rounding; the result is a boolean, never drawn",
  },
  {
    file: `${D}visuals/visualData.ts`,
    pattern: "Intl.NumberFormat",
    code: 'const TICK_LABEL = new Intl.NumberFormat("en-US", { maximumFractionDigits: 6, useGrouping: false });',
    reason: "axis-tick number formatting (rangeTicks: dates and scatter axes)",
  },
  {
    file: `${D}visuals/visualData.ts`,
    pattern: "Intl.NumberFormat",
    code: 'const grouped = new Intl.NumberFormat("en-US", {',
    reason: "axis-tick number formatting (niceStep ticks)",
  },
  {
    file: `${D}visuals/visualData.ts`,
    pattern: "toFixed",
    code: "const value = Number(((first + at) * step).toFixed(decimals)) + 0;",
    reason:
      "removes float noise from a tick position; a number, formatted afterwards by the tick label",
  },
  {
    file: `${D}visuals/visualData.ts`,
    pattern: "ASCII hyphen as a minus",
    code: "text = `-${inner}`;",
    reason:
      "numberText reads a bracketed cell `(5)` into the parseable `-5`; the result goes to Number(), never drawn",
  },
  {
    file: `${D}report/forecastDrivers.ts`,
    pattern: "hand-written missing marker",
    code: 'return `n:${negative ? "-" : ""}${whole}${fraction ? `.${fraction}` : ""}`;',
    reason: "canonical comparison key of two recorded values; never drawn",
  },
  {
    file: `${D}publishedReport.ts`,
    pattern: "ASCII hyphen as a minus",
    code: 'return `${encodeURIComponent(id)}~${sha256}${line === undefined ? "" : `-${String(line)}`}`;',
    reason: "evidence link token (id, hash, line); an address, never drawn",
  },
  {
    file: `${D}publishedReport.ts`,
    pattern: "hand-written missing marker",
    code: 'const missing = purpose === "evidence" ? "—" : "–";',
    reason:
      'the `? "—"` branch is the evidence purpose, which keeps written values; the reader branch `"–"` is a separate hit and is not exempt',
  },
  {
    file: `${D}report/ForecastCash.tsx`,
    pattern: "period label built by hand",
    code: 'const label = year ? periodLabel(`FY${String(year[0])}E`) : "";',
    reason: KEY,
  },
  {
    file: `${D}report/ForecastCash.tsx`,
    pattern: "period label built by hand",
    code: "label: periodLabel(`FY${String(key)}E`),",
    reason: KEY,
  },
  {
    file: `${D}report/forecastDrivers.ts`,
    pattern: "period label built by hand",
    code: "? periodLabel(`FY${year.written}E`)",
    reason: KEY,
  },
  {
    file: `${D}report/frontPage.ts`,
    pattern: "period label built by hand",
    code: "const label = `FY${String(Number(year) - 1)}`;",
    reason: "header text to match against table headers; never drawn",
  },
  {
    file: `${D}report/leads/businessCapital.ts`,
    pattern: "period label built by hand",
    code: "!scope.startsWith(`FY${year} `) ||",
    reason: "prefix test of a written scope cell; never drawn",
  },
  {
    file: `${D}report/leads/earningsDeltaData.ts`,
    pattern: "hand-written missing marker",
    code: 'return tone(key, `${change.sign < 0 ? "-" : ""}${String(change.magnitude)}`, current, prior);',
    reason: "signed text handed to `tone` to pick a colour; never drawn",
  },
  {
    file: `${D}report/leads/earningsQualityData.ts`,
    pattern: "hand-written missing marker",
    code: 'const amount = `${sign === "-" ? "-" : ""}${raw}`;',
    reason:
      "signed text read by readCell and used in bridge arithmetic; drawn amounts are not this string",
  },
  {
    file: `${D}report/leads/sourceReadinessData.ts`,
    pattern: "hand-written missing marker",
    code: 'const separator = writtenSeparator?.[1] ?? "—";',
    reason: "prose joiner between a readiness word and its explanation; not a figure marker",
  },
  {
    file: `${D}report/changes/model.ts`,
    pattern: "hand-written missing marker",
    code: 'const asWritten = raw === "" ? "Not stated" : raw;',
    reason: "a limitation's status word when none is written; not a figure",
  },
  {
    file: `${D}report/changes/model.ts`,
    pattern: "hand-written missing marker",
    code: 'raw === "" ? "not stated" : nothing(raw) ? "—" : statusKey(raw) || raw.toLowerCase();',
    reason: "grouping key of a status; never drawn",
  },
  {
    file: `${D}publishedReport.ts`,
    pattern: "hand-written missing marker",
    code: '? "Not stated"',
    reason:
      'the written-value purpose (purpose !== "reader", as :515); Evidence keeps written values (AGENTS.md third exception)',
  },
  {
    file: `${D}report/Downside.tsx`,
    pattern: "hand-written missing marker",
    code: ') || "Not stated"',
    reason: "fallback for a missing case label (words), not a figure; §1.2's '–' is for figures",
  },
  {
    file: `${D}report/leads/read.ts`,
    pattern: "hand-written missing marker",
    code: 'event: readerCell(event.event) || "Not stated",',
    reason: "fallback for a missing event name (words), not a figure",
  },
  {
    file: `${D}report/leads/read.ts`,
    pattern: "hand-written missing marker",
    code: 'event: readerCell(cells[event ?? -1] ?? "") || "Not stated",',
    reason: "fallback for a missing event name (words), not a figure",
  },
  {
    file: `${D}report/leads/shortSnapshotData.ts`,
    pattern: "ASCII hyphen as a minus",
    code: "const number = negative && reading.value !== 0 ? `-${reading.text}` : reading.text;",
    reason:
      "internal signed number text from an accounting bracket; drawn only through displayNumber (:194) or read with Number()",
  },
  {
    file: `${D}report/overview/read.ts`,
    pattern: "ASCII hyphen as a minus",
    code: "if (negative) return { figure: `-${negative}`, accounting: true };",
    reason: "internal normalized figure; drawn only through displayMinus/withUnit (:138-139)",
  },
  {
    file: `${D}visuals/ForecastTable.tsx`,
    pattern: "hand-written missing marker",
    code: 'const NOT_AVAILABLE = "n.a.";',
    reason:
      "compares a cell against the module's written 'n.a.' to find an empty row (:80); never drawn",
  },
];

const exempt = (hit: Hit) =>
  NOT_DISPLAY.some(
    ({ file, pattern, code }) => file === hit.file && pattern === hit.pattern && code === hit.code,
  );

const read = (file: string) =>
  readFileSync(resolve(import.meta.dirname, "..", file.replace(/^web\/src\//, "")), "utf8");

describe("L-S1d: no number, period or money unit is formatted by hand (C-P3)", () => {
  it("lists each file once", () => {
    expect(new Set(FILES).size).toBe(FILES.length);
  });

  it("finds no hand-rolled notation in the in-scope files", () => {
    const found = FILES.flatMap((file) => hits(`web/src/${file}`, read(file))).filter(
      (hit) => !exempt(hit),
    );
    expect(found.map(show), found.map(show).join("\n")).toEqual([]);
  });

  it("keeps every NOT_DISPLAY exemption on a real hit in an in-scope file", () => {
    for (const entry of NOT_DISPLAY) {
      expect(
        FILES.map((file) => `web/src/${file}`),
        entry.file,
      ).toContain(entry.file);
      const real = hits(entry.file, read(entry.file)).some(
        (hit) => hit.pattern === entry.pattern && hit.code === entry.code,
      );
      expect(real, `stale exemption: ${entry.file} [${entry.pattern}] ${entry.code}`).toBe(true);
      expect(entry.reason).not.toBe("");
    }
  });
});

describe("the matcher is not vacuous: one synthetic positive for each pattern", () => {
  const positives: readonly (readonly [string, string])[] = [
    ["toFixed", "const text = value.toFixed(2);"],
    ["toPrecision", "const text = value.toPrecision(3);"],
    ["toLocaleString", 'const text = value.toLocaleString("en-US");'],
    ["Intl.NumberFormat", 'const f = new Intl.NumberFormat("en-US");'],
    ["Intl.NumberFormat", 'const f = Intl.NumberFormat("en-US");'],
    ["period label built by hand", 'const label = "FY" + year;'],
    ["period label built by hand", "const label = `FY${year}`;"],
    ["period label built by hand", 'const label = "LTM" + end;'],
    ["period label built by hand", "const label = `LTM ${end}`;"],
    ["period label built by hand", "const label = `Q${quarter}-${year}`;"],
    ["period label built by hand", 'const short = label.replace(/^FY20/, "FY");'],
    ["period label built by hand", "const prefix = yearPrefix(first.label, first.year);"],
    ["money unit built by hand", "const text = `USD ${amount}`;"],
    ["money unit built by hand", 'const text = amount + "m";'],
    ["money unit built by hand", "const text = `${amount}m`;"],
    ["money unit built by hand", 'const unit = " millions";'],
    ["money unit built by hand", 'const unit = " million";'],
    ["ASCII hyphen as a minus", "const text = `-${magnitude}`;"],
    ["ASCII hyphen as a minus", 'const text = "-" + magnitude;'],
    ["hand-written missing marker", 'return value ?? "n/a";'],
    ["hand-written missing marker", 'return value ?? "N/A";'],
    ["hand-written missing marker", 'const cell = value || "—";'],
    ["hand-written missing marker", 'return found ? value : "-";'],
    ["hand-written missing marker", 'return "not stated";'],
    ["hand-written missing marker", 'const NONE = "Not stated";'],
    ["hand-written missing marker", 'display: "n.a.",'],
  ];

  it.each(positives)("catches %s: %s", (name, line) => {
    const hits = hand("synthetic.ts", line);
    expect(
      hits.some((hit) => hit.includes(`[${name}]`)),
      hits.join("\n"),
    ).toBe(true);
    expect(hits[0]).toMatch(/^synthetic\.ts:1 \[/);
  });

  const allowed: readonly string[] = [
    'import { displayNumber } from "@/utils/displayNumber";',
    'import { periodLabel } from "@/utils/periodLabel";',
    "const text = displayNumber(written, unit, context);",
    "const label = periodLabel(written, { kind: 'as-of' });",
    "// const text = value.toFixed(2);",
    "/** a figure drawn `FY${year}` or 'n/a' is wrong */",
    'if (cell === "—") return null;',
    'if (cell !== "-") return cell;',
    'const same = text === "not stated";',
    "const unit = `${currency} millions`;",
  ];

  it.each(allowed)("does not match %s", (line) => {
    expect(hand("synthetic.ts", line)).toEqual([]);
  });

  it("does not match a block comment, and keeps the line number of the code after it", () => {
    const hits = hand("synthetic.ts", "/*\n value.toFixed(2)\n*/\nconst a = b.toFixed(1);");
    expect(hits).toEqual(["synthetic.ts:4 [toFixed] .toFixed("]);
  });
});
