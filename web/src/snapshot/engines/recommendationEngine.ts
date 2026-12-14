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
  const capped = FLOOR_FACTORS.some((name) => factors[name] === 5);
  const score = capped ? Math.max(rounded, FLOOR_LEVEL) : rounded;
  return {
    score,
    scoreName: SCORE_NAMES[score - 1] ?? null,
    scored,
    meanText,
    floored: score > rounded,
  };
}

const DECIMAL = /^([+-]?)(\d+)(?:\.(\d*))?$/;
const MICRO = 1_000_000n;

// The difference in millionths of a basis point, rounded half away from zero, as Python quantizes
// it before banding.
function microBp(value: string | number): bigint {
  // A number this small prints in exponent form and is nowhere near a band edge.
  const text = typeof value === "number" && Math.abs(value) < 1e-6 ? "0" : String(value);
  const match = DECIMAL.exec(text);
  if (match === null) {
    throw new RangeError(`The difference must be a finite decimal, not "${text}".`);
  }
  const [, sign, whole = "", fraction = ""] = match;
  const kept = BigInt(whole + fraction.slice(0, 6).padEnd(6, "0"));
  const magnitude = kept + (fraction.charAt(6) >= "5" ? 1n : 0n);
  return sign === "-" ? -magnitude : magnitude;
}

// Methodology section 5, with the ruled edges: +40 and -40 are 3, +100 is 1, -100 is 5.
export function computeValuationScore(
  diffBp: string | number | null,
  bucketNames: number,
): number | null {
  if (diffBp === null || bucketNames < MIN_BUCKET_NAMES) return null;
  const difference = microBp(diffBp);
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
}

export interface PortfolioProposal {
  result: number | null;
  recommendationName: string | null;
  heldToMw: boolean;
  winningInstrument: string | null;
}

interface Candidate {
  name: string;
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

// Lowest is best: the result, not capped before capped, the lower Valuation, then the name.
function compareCandidates(a: Candidate, b: Candidate): number {
  return (
    (a.result ?? 0) - (b.result ?? 0) ||
    Number(a.held) - Number(b.held) ||
    a.valuation - b.valuation ||
    compareText(a.name, b.name)
  );
}

// Methodology section 7: each valued instrument's table cell, held to MW on a breach; the portfolio
// takes the best. The caller passes only the instruments eligible for the portfolio.
export function computePortfolioProposal(
  creditScore: number | null,
  instruments: readonly ProposalInstrument[],
): PortfolioProposal {
  const candidates = instruments.flatMap(({ name, valuation, breached }): Candidate[] => {
    if (valuation === null) return [];
    const cell = lookupMatrix(creditScore, valuation);
    const held = cell !== null && cell < CAP_AT && breached;
    return [{ name, valuation, result: held ? CAP_AT : cell, held }];
  });
  const [best] = candidates.sort(compareCandidates);
  const result = best?.result ?? null;
  return {
    result,
    recommendationName: result === null ? null : (RECOMMENDATION_NAMES[result - 1] ?? null),
    heldToMw: best?.held ?? false,
    winningInstrument: best?.name ?? null,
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

// An EV multiple on a positive LTM EBITDA wins; otherwise an equity value. A missing figure stays
// missing in everything that needs it.
export function solveCapitalStructureValuation({
  ltmEbitda,
  netDebt,
  evMultipleInput,
  equityValueInput,
}: CapitalStructureInputs): CapitalStructureValuation {
  const earnings = ltmEbitda !== null && ltmEbitda > 0 ? ltmEbitda : null;
  if (evMultipleInput !== null && earnings !== null) {
    const ev = evMultipleInput * earnings;
    return { ev, equity: netDebt === null ? null : ev - netDebt, multiple: evMultipleInput };
  }
  if (equityValueInput === null) return { ev: null, equity: null, multiple: null };
  const ev = netDebt === null ? null : equityValueInput + netDebt;
  return {
    ev,
    equity: equityValueInput,
    multiple: ev === null || earnings === null ? null : ev / earnings,
  };
}
