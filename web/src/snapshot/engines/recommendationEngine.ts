// The recommendation arithmetic of src/deploy_workflow/recommendation.py, for the analyst's what-if
// views. Answer key: docs/methodology/portfolio-recommendation.md sections 4 to 7, and the shared
// vectors in tests/fixtures/credit_snapshot/recommendation_parity.json. Scores and bands use exact
// integer arithmetic; only the EV solver, which takes the analyst's own numbers, uses floats.

const SCORE_NAMES = ["Strong", "Good", "Fair", "Weak", "Stressed"] as const;
const RECOMMENDATION_NAMES = ["Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW"] as const;
// Methodology section 6: row by Credit Score 1..5, column by Valuation 1..5. Literal data.
export const RECOMMENDATION_TABLE = [
  [1, 2, 2, 3, 3],
  [2, 2, 3, 3, 4],
  [2, 3, 3, 4, 4],
  [3, 3, 4, 4, 5],
  [3, 4, 4, 5, 5],
] as const;

// The 17 factors of cp2_scorecard.FACTORS; a scorecard holds each exactly once.
export const RUBRIC_FACTORS = [
  "Scale",
  "Market position",
  "Regulatory exposure",
  "Technology",
  "Barriers to entry",
  "Leverage",
  "Free cash flow",
  "Liquidity",
  "Rating trend",
  "Geographic diversification",
  "Product diversification",
  "Market share",
  "Customer concentration",
  "Market access",
  "Maturity profile",
  "Interest cover",
  "Financial policy",
] as const;

const MIN_SCORED = 12;
const FLOOR_FACTORS = ["Liquidity", "Maturity profile"] as const;
const FLOOR_LEVEL = 4;
const MIN_BUCKET_NAMES = 5;
const CAP_AT = 3; // a breached limit holds an Overweight (1 or 2) to this, MW

function checkedLevel(name: string, value: number): number {
  if (!Number.isInteger(value) || value < 1 || value > 5) {
    throw new RangeError(`${name} must be 1 to 5, not ${String(value)}.`);
  }
  return value;
}

export interface CreditScoreResult {
  score: number | null;
  scoreName: string | null;
  scored: number;
  meanText: string | null;
  floored: boolean;
}

export function computeCreditScore(
  factors: Readonly<Record<string, number | null>>,
): CreditScoreResult {
  if (
    Object.keys(factors).length !== RUBRIC_FACTORS.length ||
    !RUBRIC_FACTORS.every((name) => Object.hasOwn(factors, name))
  ) {
    throw new RangeError(
      `The scorecard must hold each of the ${String(RUBRIC_FACTORS.length)} factors exactly once.`,
    );
  }
  const levels = Object.entries(factors).flatMap(([name, level]) =>
    level === null ? [] : [checkedLevel(name, level)],
  );
  const scored = levels.length;
  if (scored < MIN_SCORED) {
    return { score: null, scoreName: null, scored, meanText: null, floored: false };
  }
  const sum = levels.reduce((total, level) => total + level, 0);
  // An exact half rounds up, toward the weaker level.
  const rounded = Math.floor((2 * sum + scored) / (2 * scored));
  const cents = Math.floor((200 * sum + scored) / (2 * scored));
  const meanText = `${String(Math.floor(cents / 100))}.${String(cents % 100).padStart(2, "0")}`;
  const capped = FLOOR_FACTORS.some((name) => Object.hasOwn(factors, name) && factors[name] === 5);
  const score = capped ? Math.max(rounded, FLOOR_LEVEL) : rounded;
  return {
    score,
    scoreName: SCORE_NAMES[score - 1] ?? null,
    scored,
    meanText,
    floored: score > rounded,
  };
}

const DECIMAL = /^([+-]?)(?:(\d+)(?:\.(\d*))?|\.(\d+))$/;
const MICRO = 1_000_000n;

// The difference in millionths of a basis point, rounded half away from zero, as Python quantizes
// it before banding.
function microBp(value: string | number): bigint {
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      throw new RangeError(`The difference must be a finite number, not ${String(value)}.`);
    }
    // Numbers this small or large print in exponent form and are nowhere near a band edge.
    if (Math.abs(value) < 1e-6) return 0n;
    if (Math.abs(value) >= 1e21) return (value > 0 ? 100n : -100n) * MICRO;
  }
  const text = String(value);
  const match = DECIMAL.exec(text);
  if (match === null) {
    throw new RangeError(`The difference must be a finite decimal, not "${text}".`);
  }
  const [, sign, whole = "", pointed, bare] = match;
  const fraction = pointed ?? bare ?? "";
  const kept = BigInt(whole + fraction.slice(0, 6).padEnd(6, "0"));
  const magnitude = kept + (fraction.charAt(6) >= "5" ? 1n : 0n);
  return sign === "-" ? -magnitude : magnitude;
}

// Methodology section 5, with the ruled edges: +40 and -40 are 3, +100 is 1, -100 is 5.
export function computeValuationScore(
  diffBp: string | number | null,
  bucketNames: number,
): number | null {
  if (!Number.isInteger(bucketNames) || bucketNames < 0) {
    throw new RangeError(`The bucket's name count must be 0 or more, not ${String(bucketNames)}.`);
  }
  if (diffBp === null) return null;
  const difference = microBp(diffBp);
  if (bucketNames < MIN_BUCKET_NAMES) return null;
  if (difference >= 100n * MICRO) return 1;
  if (difference > 40n * MICRO) return 2;
  if (difference >= -40n * MICRO) return 3;
  return difference > -100n * MICRO ? 4 : 5;
}

export function lookupMatrix(
  creditScore: number | null,
  valuationScore: number | null,
): number | null {
  const credit = creditScore === null ? null : checkedLevel("Credit Score", creditScore);
  const valued = valuationScore === null ? null : checkedLevel("Valuation", valuationScore);
  if (credit === null || valued === null) return null;
  return RECOMMENDATION_TABLE[credit - 1]?.[valued - 1] ?? null;
}

export interface ProposalInstrument {
  name: string;
  valuation: number | null;
  breached: boolean;
  rankingName?: string | null;
  assetType?: string;
  ratingBucket?: string;
  levelBp?: string | number | null;
  price?: string | number | null;
  key?: string | null;
}

export interface PortfolioProposal {
  result: number | null;
  recommendationName: string | null;
  heldToMw: boolean;
  winningInstrument: string | null;
}

interface Candidate {
  instrument: ProposalInstrument;
  valuation: number;
  result: number | null;
  held: boolean;
}

// Plain case-sensitive order by code point, as Python compares strings.
function compareText(left: string, right: string): number {
  const a = Array.from(left);
  const b = Array.from(right);
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const gap = (a[i]?.codePointAt(0) ?? 0) - (b[i]?.codePointAt(0) ?? 0);
    if (gap !== 0) return gap;
  }
  return a.length - b.length;
}

function parseExactNumber(value: string | number): {
  sign: -1 | 0 | 1;
  whole: string;
  frac: string;
  raw: string;
} {
  if (typeof value === "number" && !Number.isFinite(value)) {
    throw new RangeError(`The figure must be a finite number, not ${String(value)}.`);
  }
  const raw = String(value);
  const match = DECIMAL.exec(raw);
  if (match === null) {
    throw new RangeError(`The figure must be a finite decimal, not "${raw}".`);
  }
  const [, signChar, intRaw = "", pointed, bare] = match;
  const whole = intRaw.replace(/^0+/, "");
  const frac = (pointed ?? bare ?? "").replace(/0+$/, "");
  const sign: -1 | 0 | 1 = whole === "" && frac === "" ? 0 : signChar === "-" ? -1 : 1;
  return { sign, whole, frac, raw };
}

function compareNumberKey(
  left: string | number | null | undefined,
  right: string | number | null | undefined,
): number {
  const aNull = left === null || left === undefined;
  const bNull = right === null || right === undefined;
  if (aNull || bNull) return Number(!aNull) - Number(!bNull);
  const a = parseExactNumber(left);
  const b = parseExactNumber(right);
  if (a.sign !== b.sign) return a.sign - b.sign;
  const mag =
    a.whole.length !== b.whole.length
      ? a.whole.length - b.whole.length
      : compareText(a.whole, b.whole) || compareText(a.frac, b.frac);
  return (a.sign < 0 ? -mag : mag) || compareText(a.raw, b.raw);
}

function compareTieKey(a: ProposalInstrument, b: ProposalInstrument): number {
  return (
    compareText(a.rankingName ?? a.name, b.rankingName ?? b.name) ||
    compareText(a.assetType ?? "", b.assetType ?? "") ||
    compareText(a.ratingBucket ?? "", b.ratingBucket ?? "") ||
    compareNumberKey(a.levelBp, b.levelBp) ||
    compareNumberKey(a.price, b.price) ||
    compareText(a.key ?? "", b.key ?? "") ||
    compareText(a.name, b.name)
  );
}

// Lowest is best: the result, not capped before capped, the lower Valuation, then _tie_key.
function compareCandidates(a: Candidate, b: Candidate): number {
  return (
    (a.result ?? 0) - (b.result ?? 0) ||
    Number(a.held) - Number(b.held) ||
    a.valuation - b.valuation ||
    compareTieKey(a.instrument, b.instrument)
  );
}

// Methodology section 7: each valued instrument's table cell, held to MW on a breach; the portfolio
// takes the best. The caller passes only the instruments eligible for the portfolio.
export function computePortfolioProposal(
  creditScore: number | null,
  instruments: readonly ProposalInstrument[],
): PortfolioProposal {
  if (creditScore !== null) checkedLevel("Credit Score", creditScore);
  const candidates = instruments.flatMap((instrument): Candidate[] => {
    if (instrument.valuation === null) return [];
    const cell = lookupMatrix(creditScore, instrument.valuation);
    const held = cell !== null && cell < CAP_AT && instrument.breached;
    return [{ instrument, valuation: instrument.valuation, result: held ? CAP_AT : cell, held }];
  });
  const [best] = candidates.sort(compareCandidates);
  const result = best?.result ?? null;
  return {
    result,
    recommendationName: result === null ? null : (RECOMMENDATION_NAMES[result - 1] ?? null),
    heldToMw: best?.held ?? false,
    winningInstrument: best?.instrument.name ?? null,
  };
}

export interface CapitalStructureInputs {
  ltmEbitda: number | null;
  netDebt: number | null;
  evMultipleInput: number | null;
  equityValueInput: number | null;
}

export interface CapitalStructureValuation {
  ev: number | null;
  equity: number | null;
  multiple: number | null;
}

// A missing figure passes through; NaN and either infinity are refused, going in or coming out.
function finite(name: string, value: number | null): number | null {
  if (value !== null && !Number.isFinite(value)) {
    throw new RangeError(`${name} must be a finite number, not ${String(value)}.`);
  }
  return value;
}

// An EV multiple on a positive LTM EBITDA wins; otherwise an equity value. A missing figure stays
// missing in everything that needs it.
export function solveCapitalStructureValuation({
  ltmEbitda,
  netDebt,
  evMultipleInput,
  equityValueInput,
}: CapitalStructureInputs): CapitalStructureValuation {
  finite("LTM EBITDA", ltmEbitda);
  finite("Net debt", netDebt);
  finite("EV multiple", evMultipleInput);
  finite("Equity value", equityValueInput);
  const earnings = ltmEbitda !== null && ltmEbitda > 0 ? ltmEbitda : null;
  if (evMultipleInput !== null && earnings !== null) {
    const ev = evMultipleInput * earnings;
    const equity = netDebt === null ? null : ev - netDebt;
    return { ev: finite("EV", ev), equity: finite("Equity", equity), multiple: evMultipleInput };
  }
  if (equityValueInput === null) return { ev: null, equity: null, multiple: null };
  const ev = netDebt === null ? null : equityValueInput + netDebt;
  const multiple = ev === null || earnings === null ? null : ev / earnings;
  return {
    ev: finite("EV", ev),
    equity: equityValueInput,
    multiple: finite("EV multiple", multiple),
  };
}
