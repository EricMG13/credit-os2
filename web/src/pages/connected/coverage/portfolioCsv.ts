import {
  commonPeriod,
  factAt,
  factsOf,
  latestRun,
  periodsOf,
  type Coverage,
  type Issuer,
} from "../coverageData";

export type HoldingInput = {
  issuer: string;
  weightPct: number;
  rating: string;
  seniority: string;
  currency: string;
  sector?: string;
  maturityYear?: number | null;
};

export type ParseResult = {
  holdings: HoldingInput[];
  errors: string[];
};

export type CoverageStatus = "covered" | "partial" | "missing" | "stale";

export type JoinedHolding = {
  input: HoldingInput;
  matchedIssuer: Issuer | null;
  sector: string;
  netLeverage: number | null;
  netLeveragePeriod: string | null;
  interestCover: number | null;
  interestCoverPeriod: string | null;
  coverageStatus: CoverageStatus;
  missingFields: string[];
  asOf: string | null;
  reportFolder: string | null;
};

const NET_LEVERAGE_FIELD = "cp-1/leverage/net-debt-ebitda";
const INTEREST_COVER_FIELD = "cp-1/interest-cover/ebitda-cash-interest";
const STALE_DAYS = 180;

function parseFiniteNumber(raw: unknown): number | null {
  if (typeof raw === "number") return Number.isFinite(raw) ? raw : null;
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim().replace(/%$/, "").trim();
  if (!/^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/.test(trimmed)) return null;
  const n = Number(trimmed.replaceAll(",", ""));
  return Number.isFinite(n) ? n : null;
}

function parseOptionalYear(raw: unknown): { year: number | null; valid: boolean } {
  if (raw === undefined || raw === null || (typeof raw === "string" && raw.trim() === "")) {
    return { year: null, valid: true };
  }
  const n = parseFiniteNumber(raw);
  if (n === null || !Number.isInteger(n) || n < 1990 || n > 2100) {
    return { year: null, valid: false };
  }
  return { year: n, valid: true };
}

/** Splits RFC-4180 CSV text into rows while preserving embedded newlines inside quoted fields. */
export function parseCsvRows(text: string): { rows: string[][]; unclosedQuote: boolean } {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let inQuotes = false;
  let hasContent = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === '"') {
      hasContent = true;
      if (inQuotes && text[i + 1] === '"') {
        cell += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      hasContent = true;
      row.push(cell.trim());
      cell = "";
    } else if ((ch === "\n" || ch === "\r") && !inQuotes) {
      if (ch === "\r" && text[i + 1] === "\n") i += 1;
      if (hasContent || row.length > 0) {
        row.push(cell.trim());
        rows.push(row);
      }
      row = [];
      cell = "";
      hasContent = false;
    } else {
      if (ch !== undefined && (inQuotes || !/^\s$/.test(ch))) hasContent = true;
      cell += ch ?? "";
    }
  }
  if (hasContent || row.length > 0) {
    row.push(cell.trim());
    rows.push(row);
  }
  return { rows, unclosedQuote: inQuotes };
}

/** Normalizes a currency code, returning "Unspecified" for missing or placeholder values. */
export function normalizeCurrency(raw: unknown): string {
  const trimmed = typeof raw === "string" ? raw.trim() : "";
  if (!trimmed || trimmed.toLowerCase() === "unspecified") return "Unspecified";
  return trimmed.toUpperCase();
}

/** Clamps non-finite or negative weights to zero for aggregation. */
export function safeWeight(weightPct: number): number {
  return Number.isFinite(weightPct) && weightPct > 0 ? weightPct : 0;
}

function normalizeHeader(header: string): string {
  return header.toLowerCase().replace(/[^a-z0-9]/g, "");
}

function buildHoldingRecord(
  rowNumber: number,
  raw: Record<string, unknown>,
): { holding: HoldingInput | null; error: string | null } {
  const issuer = typeof raw.issuer === "string" ? raw.issuer.trim() : "";
  if (!issuer) return { holding: null, error: `Row ${String(rowNumber)}: missing issuer name.` };
  const weight = parseFiniteNumber(raw.weightPct);
  if (weight === null || weight < 0) {
    return {
      holding: null,
      error: `Row ${String(rowNumber)} (${issuer}): weightPct must be a finite non-negative number.`,
    };
  }
  const rating =
    typeof raw.rating === "string" && raw.rating.trim() ? raw.rating.trim() : "Unrated";
  const seniority =
    typeof raw.seniority === "string" && raw.seniority.trim()
      ? raw.seniority.trim()
      : "Unspecified";
  const currency = normalizeCurrency(raw.currency);
  const sector =
    typeof raw.sector === "string" && raw.sector.trim() ? raw.sector.trim() : undefined;
  const yearCheck = parseOptionalYear(raw.maturityYear);
  if (!yearCheck.valid) {
    return {
      holding: null,
      error: `Row ${String(rowNumber)} (${issuer}): invalid maturityYear.`,
    };
  }
  return {
    holding: {
      issuer,
      weightPct: weight,
      rating,
      seniority,
      currency,
      ...(sector ? { sector } : {}),
      maturityYear: yearCheck.year,
    },
    error: null,
  };
}

const CSV_ALIASES: Record<string, keyof HoldingInput> = {
  issuer: "issuer",
  issuername: "issuer",
  company: "issuer",
  name: "issuer",
  weightpct: "weightPct",
  weight: "weightPct",
  navpct: "weightPct",
  pctnav: "weightPct",
  rating: "rating",
  seniority: "seniority",
  currency: "currency",
  ccy: "currency",
  sector: "sector",
  maturityyear: "maturityYear",
  maturity: "maturityYear",
};

/** Parses CSV text into validated holdings, rejecting non-finite numbers instead of coercing to zero. */
export function parseHoldingsCsv(text: string): ParseResult {
  const { rows, unclosedQuote } = parseCsvRows(text);
  if (unclosedQuote) {
    return { holdings: [], errors: ["CSV contains an unclosed quoted field."] };
  }
  if (rows.length < 2) {
    return { holdings: [], errors: ["CSV requires a header row and at least one holding row."] };
  }
  const headers = (rows[0] ?? []).map((cell) => CSV_ALIASES[normalizeHeader(cell)]);
  if (!headers.includes("issuer") || !headers.includes("weightPct")) {
    return {
      holdings: [],
      errors: ["CSV header must include issuer and weightPct (or weight) columns."],
    };
  }
  const holdings: HoldingInput[] = [];
  const errors: string[] = [];
  for (let i = 1; i < rows.length; i += 1) {
    const cells = rows[i] ?? [];
    const record: Record<string, unknown> = {};
    headers.forEach((field, col) => {
      if (field) record[field] = cells[col] ?? "";
    });
    const parsed = buildHoldingRecord(i + 1, record);
    if (parsed.error) errors.push(parsed.error);
    if (parsed.holding) holdings.push(parsed.holding);
  }
  return { holdings, errors };
}

/** Parses JSON array (or `{ holdings: [...] }`) into validated holdings. */
export function parseHoldingsJson(text: string): ParseResult {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return { holdings: [], errors: ["JSON could not be parsed."] };
  }
  const rows = Array.isArray(raw)
    ? raw
    : typeof raw === "object" &&
        raw !== null &&
        Array.isArray((raw as { holdings?: unknown }).holdings)
      ? (raw as { holdings: unknown[] }).holdings
      : null;
  if (!rows) {
    return {
      holdings: [],
      errors: ["JSON must be an array of holdings or an object with a holdings array."],
    };
  }
  const holdings: HoldingInput[] = [];
  const errors: string[] = [];
  rows.forEach((entry, idx) => {
    if (typeof entry !== "object" || entry === null || Array.isArray(entry)) {
      errors.push(`Item ${String(idx + 1)}: expected an object.`);
      return;
    }
    const obj = entry as Record<string, unknown>;
    const normalized: Record<string, unknown> = {
      issuer: obj.issuer ?? obj.issuer_name ?? obj.name,
      weightPct: obj.weightPct ?? obj.weight_pct ?? obj.weight,
      rating: obj.rating,
      seniority: obj.seniority,
      currency: obj.currency ?? obj.ccy,
      sector: obj.sector,
      maturityYear: obj.maturityYear ?? obj.maturity_year,
    };
    const parsed = buildHoldingRecord(idx + 1, normalized);
    if (parsed.error) errors.push(parsed.error);
    if (parsed.holding) holdings.push(parsed.holding);
  });
  return { holdings, errors };
}

/** Generates an explicitly synthetic exploration portfolio matched to loaded Coverage issuers. */
export function buildSyntheticExampleHoldings(issuers: readonly Issuer[]): HoldingInput[] {
  const sample = issuers.slice(0, 5);
  if (sample.length === 0) return [];
  const rawWeights = [3.8, 3.2, 2.9, 2.4, 2.1].slice(0, sample.length);
  const scale = 100 / rawWeights.reduce((acc, w) => acc + w, 0);
  const ratings = ["BB-", "B+", "B", "CCC+", "B-"];
  const seniorities = [
    "1L Senior Secured",
    "Senior Secured Notes",
    "1L Term Loan",
    "Senior Unsecured",
    "1L Term Loan",
  ];
  const currencies = ["USD", "EUR", "USD", "EUR", "GBP"];
  const years = [2027, 2028, 2029, 2027, 2030];
  let running = 0;
  return sample.map((issuer, idx) => {
    const isLast = idx === sample.length - 1;
    const weightPct = isLast
      ? Math.round((100 - running) * 100) / 100
      : Math.round((rawWeights[idx] ?? 1) * scale * 100) / 100;
    running += weightPct;
    return {
      issuer: issuer.key,
      weightPct,
      rating: ratings[idx % ratings.length] ?? "B",
      seniority: seniorities[idx % seniorities.length] ?? "1L Senior Secured",
      currency: currencies[idx % currencies.length] ?? "USD",
      ...(issuer.sector ? { sector: issuer.sector } : {}),
      maturityYear: years[idx % years.length] ?? 2028,
    };
  });
}

/** Normalizes an issuer or dimension label for case- and whitespace-insensitive matching. */
export function normalizeKey(text: string): string {
  return text.trim().toLowerCase().replace(/\s+/g, " ");
}

/** Finds a Coverage issuer matching a name or key case- and whitespace-insensitively. */
export function findMatchingIssuer(name: string, issuers: readonly Issuer[]): Issuer | null {
  const target = normalizeKey(name);
  if (!target) return null;
  const keyed = issuers.find((issuer) => normalizeKey(issuer.key) === target);
  if (keyed) return keyed;
  const named = issuers.filter((issuer) => normalizeKey(issuer.name) === target);
  return named.length === 1 ? (named[0] ?? null) : null;
}

/** Canonicalizes an obligor name or key against loaded Coverage issuers, falling back to normalized name. */
export function canonicalObligorKey(name: string, issuers: readonly Issuer[]): string {
  const matched = findMatchingIssuer(name, issuers);
  return matched ? normalizeKey(matched.key) : normalizeKey(name);
}

function readLatestNumericMetric(
  data: Coverage,
  issuer: Issuer,
  fieldId: string,
): { value: number | null; period: string | null } {
  const run = latestRun(issuer);
  if (!run) return { value: null, period: null };
  const preferred = commonPeriod(data, [issuer], fieldId);
  const ordered = periodsOf(data, [issuer], fieldId).reverse();
  const candidatePeriods = preferred
    ? [preferred, ...ordered.filter((period) => period !== preferred)]
    : ordered;
  const allFacts = factsOf(data, run.key, fieldId);
  for (const period of candidatePeriods) {
    if (allFacts.filter((fact) => fact.period === period).length > 1) {
      return { value: null, period: null };
    }
    const fact = factAt(data, run.key, fieldId, period);
    if (fact && !fact.gap && fact.at !== null && Number.isFinite(fact.at)) {
      return fact.unit?.trim().toLowerCase() === "x"
        ? { value: fact.at, period }
        : { value: null, period: null };
    }
  }
  return { value: null, period: null };
}

function isDateStale(asOf: string | null, referenceDate: string): boolean {
  if (!asOf || !/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !/^\d{4}-\d{2}-\d{2}$/.test(referenceDate)) {
    return false;
  }
  const asOfMs = Date.parse(`${asOf}T00:00:00Z`);
  const refMs = Date.parse(`${referenceDate}T00:00:00Z`);
  if (!Number.isFinite(asOfMs) || !Number.isFinite(refMs)) return false;
  return (refMs - asOfMs) / 86_400_000 > STALE_DAYS;
}

/** Joins uploaded holdings against real Coverage issuer records without inventing missing values. */
export function joinHoldingsWithCoverage(
  holdings: readonly HoldingInput[],
  data: Coverage,
  referenceDate = new Date().toISOString().slice(0, 10),
): JoinedHolding[] {
  return holdings.map((input) => {
    const matchedIssuer = findMatchingIssuer(input.issuer, data.issuers);
    const run = matchedIssuer ? latestRun(matchedIssuer) : undefined;
    const sector = input.sector || matchedIssuer?.sector || "Unassigned";
    if (!matchedIssuer || !run) {
      return {
        input,
        matchedIssuer,
        sector,
        netLeverage: null,
        netLeveragePeriod: null,
        interestCover: null,
        interestCoverPeriod: null,
        coverageStatus: "missing",
        missingFields: ["No published Coverage run"],
        asOf: null,
        reportFolder: null,
      };
    }
    const lev = readLatestNumericMetric(data, matchedIssuer, NET_LEVERAGE_FIELD);
    const cov = readLatestNumericMetric(data, matchedIssuer, INTEREST_COVER_FIELD);
    const missingFields: string[] = [];
    if (lev.value === null) missingFields.push("Net leverage");
    if (cov.value === null) missingFields.push("Interest cover");
    const stale = isDateStale(run.asOf, referenceDate);
    let coverageStatus: CoverageStatus = "covered";
    if (lev.value === null && cov.value === null) coverageStatus = "missing";
    else if (stale) coverageStatus = "stale";
    else if (missingFields.length > 0) coverageStatus = "partial";

    return {
      input,
      matchedIssuer,
      sector,
      netLeverage: lev.value,
      netLeveragePeriod: lev.period,
      interestCover: cov.value,
      interestCoverPeriod: cov.period,
      coverageStatus,
      missingFields,
      asOf: run.asOf,
      reportFolder: run.folder,
    };
  });
}
