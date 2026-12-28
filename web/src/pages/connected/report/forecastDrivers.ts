import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { containsReference, readerText } from "../publishedReport";
import { items, record, word } from "../visuals/visualData";

const DRIVER_NAMES: Record<string, string> = {
  revenue_growth: "Revenue growth",
  ebitda_margin: "EBITDA margin",
  capex_pct_revenue: "Capital expenditure, share of revenue",
  tax_wc_pct_revenue: "Tax and working capital, share of revenue",
  cash_tax_pct_revenue: "Cash tax, share of revenue",
  working_capital_pct_revenue: "Working capital, share of revenue",
  interest_rate: "Interest rate",
  dividends: "Dividends",
  debt_repayment: "Debt repayment",
  ebitda_decline: "Downside EBITDA decline",
  rate_increase: "Downside cash-interest increase",
  rate_increase_base: "First-year cash interest before the shock",
};
const FRACTIONS = new Set([
  "revenue_growth",
  "ebitda_margin",
  "capex_pct_revenue",
  "tax_wc_pct_revenue",
  "cash_tax_pct_revenue",
  "working_capital_pct_revenue",
  "interest_rate",
  "ebitda_decline",
  "rate_increase",
]);
const SPLIT_TAX_WC = ["cash_tax_pct_revenue", "working_capital_pct_revenue"];
const MONEY = new Set(["dividends", "debt_repayment", "rate_increase_base"]);
/** Stated once, for the first forecast year: the cash interest the increase is applied to. */
const FIRST_YEAR_ONLY = "rate_increase_base";
const DRIVER_GROUPS = [
  ["base_drivers", "Base case"],
  ["upside_drivers", "Upside case"],
  ["downside_drivers", "Downside drivers"],
] as const;
const SHOCK = "downside_shock";

/**
 * The drivers with the two split tax drivers placed straight after the combined one they add up
 * to, wherever the module wrote them; every other driver keeps its recorded order.
 */
export function besideCombined<T>(drivers: T[], keyOf: (driver: T) => string): T[] {
  const rest = drivers.filter((driver) => !SPLIT_TAX_WC.includes(keyOf(driver)));
  const at = rest.findIndex((driver) => keyOf(driver) === "tax_wc_pct_revenue");
  if (at < 0) return drivers;
  const split = SPLIT_TAX_WC.flatMap((key) => drivers.filter((driver) => keyOf(driver) === key));
  return [...rest.slice(0, at + 1), ...split, ...rest.slice(at + 1)];
}

/** One recorded value as recorded; null where the case states nothing for that year. */
type Recorded = string | null;

/** The recorded values, each exactly as recorded; null when the case states nothing. */
function recordedValues(raw: unknown): Recorded[] | null {
  if (raw === undefined || raw === null || (typeof raw === "number" && !Number.isFinite(raw)))
    return null;
  const blank = (text: Recorded) => text === null || text.trim() === "";
  if (typeof raw === "string" || typeof raw === "number") {
    return blank(String(raw)) ? null : [String(raw)];
  }
  const values = record(raw).values;
  if (!Array.isArray(values)) return null;
  const recorded = values.map((item: unknown) =>
    typeof item === "string" || (typeof item === "number" && Number.isFinite(item))
      ? String(item)
      : null,
  );
  if (recorded.every(blank)) return null;
  return recorded.map((text) => (blank(text) ? null : text));
}

/**
 * The first-year cash interest the downside increase is applied to: one scalar, trimmed. A string
 * or a finite number (0 is a figure); blank, a values list, an object or a boolean is not stated.
 */
export function recordedBase(raw: unknown): string | null {
  const text =
    typeof raw === "string"
      ? raw.trim()
      : typeof raw === "number" && Number.isFinite(raw)
        ? String(raw)
        : "";
  return text === "" ? null : text;
}

/** The downside shock as recorded, its base cleaned to what `recordedBase` reads (or left out). */
function shockRecord(document: Record<string, unknown>) {
  const { [FIRST_YEAR_ONLY]: raw, ...rest } = record(document[SHOCK]);
  const base = recordedBase(raw);
  return base === null ? rest : { ...rest, [FIRST_YEAR_ONLY]: base };
}

/** A number written with an exponent as the same number in plain decimals, digit for digit. */
export function plainDecimal(text: string) {
  const parts = /^(-?)(\d+)(?:\.(\d+))?[eE]([+-]?\d+)$/u.exec(text.trim());
  if (!parts) return text;
  const digits = `${parts[2] ?? ""}${parts[3] ?? ""}`;
  const point = (parts[2] ?? "").length + Number(parts[4]);
  if (!Number.isSafeInteger(point) || Math.abs(point) > 10_000) return text;
  const body =
    point <= 0
      ? `0.${"0".repeat(-point)}${digits}`
      : point >= digits.length
        ? `${digits}${"0".repeat(point - digits.length)}`
        : `${digits.slice(0, point)}.${digits.slice(point)}`;
  const whole = body.replace(/^0+(?=\d)/u, "");
  return `${parts[1] ?? ""}${whole}`;
}

const PLAIN = /^-?\d+(?:\.\d+)?$/u;
const PERCENT = /^-?\d+(?:\.\d+)?\s*%$/u;

/** The form a recorded value is written in: a plain decimal, a percent, or other text. */
function formOf(text: Recorded) {
  if (text === null) return "gap";
  const plain = plainDecimal(text.trim());
  if (PLAIN.test(plain)) return "plain";
  return PERCENT.test(text.trim()) ? "percent" : "text";
}

/** Two recorded values: equal, different, or written in forms that cannot be compared. */
function compareOne(a: Recorded, b: Recorded): "same" | "differs" | "unlike" {
  const forms = [formOf(a), formOf(b)];
  if (a === null || b === null) return a === b ? "same" : "differs";
  if (forms[0] !== forms[1]) return "unlike";
  const key = forms[0] === "percent" ? (t: string) => t.replace(/\s*%$/u, "") : plainDecimal;
  return forms[0] === "text"
    ? a === b
      ? "same"
      : "differs"
    : canonical(key(a)) === canonical(key(b))
      ? "same"
      : "differs";
}

/** A recorded number in one canonical spelling (0.40 and 0.4 agree); anything else exactly. */
function canonical(text: string) {
  const parts = /^(-?)(\d+)(?:\.(\d+))?$/u.exec(text.trim());
  if (!parts) return `s:${text}`;
  const whole = (parts[2] ?? "0").replace(/^0+(?=\d)/u, "");
  const fraction = (parts[3] ?? "").replace(/0+$/u, "");
  const negative = parts[1] === "-" && (whole !== "0" || fraction !== "");
  return `n:${negative ? "-" : ""}${whole}${fraction ? `.${fraction}` : ""}`;
}

/** One recorded value is a scalar and stands for every year. */
function compareValues(a: Recorded[], b: Recorded[]) {
  const pairs: [Recorded, Recorded][] =
    a.length === 1 && b.length >= 1
      ? b.map((text) => [a[0] ?? null, text])
      : b.length === 1
        ? a.map((text) => [text, b[0] ?? null])
        : a.length === b.length
          ? a.map((text, at) => [text, b[at] ?? null])
          : [];
  if (!pairs.length) return "differs";
  const results = pairs.map(([x, y]) => compareOne(x, y));
  return results.includes("differs") ? "differs" : results.includes("unlike") ? "unlike" : "same";
}

export function amountUnit(document: Record<string, unknown>) {
  const currency = word(document.currency);
  if (!currency) return "currency not recorded";
  const scale = document.scale;
  if (scale === 1 || scale === "1") return `${currency} millions`;
  if (scale === 1000 || scale === "1000") return `${currency} thousands`;
  const text = typeof scale === "number" || typeof scale === "string" ? String(scale) : "";
  return `${currency}; scale ${text || "not recorded"}`;
}

type DriverCell = {
  text: string;
  /** The text year by year; null is a year the case states nothing for. */
  parts: Recorded[];
  /** The values exactly as recorded (a number with an exponent is drawn as plain decimals). */
  title: string;
  /** Both base and this case state the driver, in forms that cannot be compared as numbers. */
  unlike: boolean;
  stated: boolean;
  /** Both base and this case state the driver and the recorded numbers differ. */
  differs: boolean;
  /** This case states the driver and base does not. */
  only: boolean;
};

const NOT_STATED: DriverCell = {
  text: displayNumber(null),
  parts: [],
  title: "",
  unlike: false,
  stated: false,
  differs: false,
  only: false,
};

/**
 * The forecast inputs' drivers as a table: one row per driver any case states and one column per
 * case that states something: base, upside and downside drivers when they state a driver, and the
 * downside shock as its own column, named `shockName`. Values are shown as recorded. A driver a
 * case does not state reads "Not stated": nothing is inherited from base. A cell differs only
 * when base and the case both state the driver and the recorded numbers differ.
 */
export function driverTable(document: Record<string, unknown>, shockName = "Downside case") {
  const years = items(document.years).map((entry) => {
    const year = record(entry).year;
    return typeof year === "number" ? String(year) : word(year);
  });
  const shock = shockRecord(document);
  const states = (group: string) =>
    Object.values(record(document[group])).some((raw) => recordedValues(raw) !== null);
  const groups = DRIVER_GROUPS.filter(([key], at) => at === 0 || states(key)).map(
    ([key, name]) => ({ key, name, shock: false }),
  );
  const shockKeys = Object.keys(shock).filter((key) => recordedValues(shock[key]) !== null);
  const cases = shockKeys.length
    ? [...groups, { key: SHOCK, name: shockName, shock: true }]
    : groups;
  const unit = amountUnit(document);
  const driverKeys = besideCombined(
    [...new Set(groups.flatMap(({ key }) => Object.keys(record(document[key]))))],
    (key) => key,
  ).filter((key) => groups.some(({ key: group }) => recordedValues(record(document[group])[key])));
  const rows = [
    ...driverKeys.map((key) => ({ key, isShock: false })),
    ...shockKeys.map((key) => ({ key, isShock: true })),
  ].map(({ key, isShock }) => {
    const values = cases.map(({ key: group, shock: inShock }) =>
      inShock === isShock ? recordedValues((inShock ? shock : record(document[group]))[key]) : null,
    );
    const base = isShock ? null : (values[0] ?? null);
    const cells = values.map((recorded, at): DriverCell => {
      if (!recorded) return NOT_STATED;
      const first = recorded[0] ?? null;
      const every =
        recorded.length > 1 &&
        first !== null &&
        recorded.every((text) => text !== null && compareOne(text, first) === "same");
      const shown = recorded.map((text) => (text === null ? null : plainDecimal(text)));
      const parts = every ? [`${plainDecimal(first)} each year`] : shown;
      const counted = at > 0 && !isShock;
      const compared = counted && base !== null ? compareValues(base, recorded) : "same";
      return {
        text: parts.map((part) => part ?? displayNumber(null)).join(" · "),
        parts,
        title: recorded.map((text) => text ?? displayNumber(null)).join(" · "),
        unlike: compared === "unlike",
        stated: true,
        differs: compared === "differs",
        only: counted && base === null,
      };
    });
    const firstStating = cases.find((_, at) => values[at] !== null)?.key ?? "";
    return {
      id: `${isShock ? SHOCK : firstStating}.${key}`,
      key,
      name: DRIVER_NAMES[key] ?? key.replaceAll("_", " "),
      shock: isShock,
      unit: FRACTIONS.has(key) ? "Fraction" : MONEY.has(key) ? unit : "unit not recorded",
      cells,
    };
  });
  return { years, cases, rows };
}

export type PlanningCase = "base" | "upside" | "downside" | "all";

export function planningCaseFor(group: string): Exclude<PlanningCase, "all"> | null {
  if (/^base(?: case)?$/iu.test(group)) return "base";
  if (/^upside\b/iu.test(group)) return "upside";
  if (/^downside\b/iu.test(group)) return "downside";
  return null;
}

const PLANNING = [
  { key: "base_drivers", name: "Base", case: "base", shock: false },
  { key: "upside_drivers", name: "Upside", case: "upside", shock: false },
  { key: "downside_drivers", name: "Downside drivers", case: "downside", shock: false },
  { key: SHOCK, name: "Downside shock", case: "downside", shock: true },
] as const;

const GROUPS = ["Growth and margin", "Cash uses", "Financing"] as const;

function driverGroup(key: string): (typeof GROUPS)[number] {
  if (["revenue_growth", "ebitda_margin", "ebitda_decline"].includes(key)) return GROUPS[0];
  if (["interest_rate", "debt_repayment", "rate_increase", FIRST_YEAR_ONLY].includes(key))
    return GROUPS[2];
  return GROUPS[1];
}

function planningYears(document: Record<string, unknown>) {
  const years = items(document.years).map((entry) => {
    const { year, start, end } = record(entry);
    const written = typeof year === "number" ? String(year) : word(year);
    return { written, start: word(start), end: word(end) };
  });
  const names = years.map(({ written }) => written);
  // Preserve input order. Repeated or unreadable year keys cannot own driver values.
  return years.map((year) => ({
    ...year,
    label:
      /^\d{4}$/u.test(year.written) &&
      names.indexOf(year.written) === names.lastIndexOf(year.written)
        ? periodLabel(`FY${year.written}E`)
        : null,
  }));
}

/** The forecast years the inputs name that carry a readable label, for the page's period kinds. */
export function inputPeriods(document: Record<string, unknown>): { label: string }[] {
  return planningYears(document).flatMap(({ label }) => (label === null ? [] : [{ label }]));
}

function planningValue(raw: unknown, index: number) {
  const values = recordedValues(raw);
  return values?.[typeof raw === "number" || typeof raw === "string" ? 0 : index] ?? null;
}

const MULTIPLE = /^-?\d+(?:\.\d+)?\s*x$/iu;

function displayDriver(text: Recorded, unit: string) {
  if (text === null) return "–";
  const original = plainDecimal(text.trim());
  if (containsReference(original)) return "See Evidence";
  if (PERCENT.test(original)) return displayNumber(original.replace(/\s*%$/u, ""), "%", "table");
  if (MULTIPLE.test(original)) return displayNumber(original.replace(/\s*x$/iu, ""), "x", "table");
  const presentation = displayNumber(original, unit, "table");
  return readerText(presentation);
}

export type DownsideInputs = "drivers" | "shock" | "shock-own" | "unresolved";

export function planningGrid(
  document: Record<string, unknown>,
  selection: PlanningCase,
  downside?: DownsideInputs,
) {
  const years = planningYears(document);
  const sources = PLANNING.map(({ key, ...item }) => ({
    ...item,
    key,
    drivers: key === SHOCK ? shockRecord(document) : record(document[key]),
  })).filter(({ case: name, shock, drivers }) => {
    if (!Object.values(drivers).some((raw) => recordedValues(raw) !== null)) return false;
    if (selection !== "downside" || name !== "downside" || downside === undefined) return true;
    if (downside === "unresolved") return false;
    return shock ? downside !== "drivers" : downside === "drivers" || downside === "shock-own";
  });
  const available = sources.some(({ case: name }) => name === selection);
  const visible = sources.filter(
    ({ case: name }) => name === "base" || selection === "all" || name === selection,
  );
  const unit = amountUnit(document);
  const ids = [
    ...new Set(
      visible.flatMap(({ drivers, shock }) =>
        Object.keys(drivers).map((key) => `${shock ? SHOCK : "drivers"}.${key}`),
      ),
    ),
  ];
  const rows = besideCombined(ids, (id) => id.split(".")[1] ?? id).flatMap((id) => {
    const [kind, key] = id.split(".");
    if (!key) return [];
    const shock = kind === SHOCK;
    const written = visible.filter(
      (item) => item.shock === shock && recordedValues(item.drivers[key]),
    );
    if (!written.length) return [];
    const base = shock ? undefined : written.find(({ case: name }) => name === "base");
    const compare = written.filter((item) => item !== base);
    const fraction = FRACTIONS.has(key);
    const displayUnit = fraction
      ? "fraction"
      : MONEY.has(key) && word(document.currency)
        ? unit
        : "";
    return [
      {
        id,
        name: DRIVER_NAMES[key] ?? key.replaceAll("_", " "),
        group: driverGroup(key),
        unit: fraction ? "%" : MONEY.has(key) ? unit : "",
        shock,
        inputs: [
          ...written.map((item) => [item.key, key]),
          ...(shock
            ? items(document.scope_limits).flatMap((note, index) =>
                /downside shock.*cash interest/i.test(word(note))
                  ? [["scope_limits", String(index)]]
                  : [],
              )
            : []),
        ],
        cells: years.map(({ label }, index) => {
          if (label === null) return { base: "–", changes: [] };
          const value = planningValue(base?.drivers[key], index);
          return {
            base: displayDriver(value, displayUnit),
            changes: compare.flatMap((item) => {
              const other =
                shock && key === FIRST_YEAR_ONLY && index !== 0
                  ? null
                  : planningValue(item.drivers[key], index);
              return !shock && compareOne(value, other) === "same"
                ? []
                : [{ name: item.name, text: displayDriver(other, displayUnit) }];
            }),
          };
        }),
      },
    ];
  });
  return {
    years,
    available,
    groups: GROUPS.map((name) => ({
      name,
      rows: rows.filter(({ group }) => group === name),
    })).filter(({ rows }) => rows.length),
  };
}
