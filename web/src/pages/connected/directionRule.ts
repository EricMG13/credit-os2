/**
 * The direction rule (spec 2026-11-30 section 1.9.2, DESIGN.md "Better and worse"): one table gives each measure
 * its better direction, whether it reads its endpoints, its `tone()` keys and its Coverage field ids, and one
 * function turns a change into a verdict. This file imports nothing from `signal.ts` or `coverage/`.
 */
export interface DirectionRule {
  direction: "lower" | "higher";
  /** True only for the four multiples: both endpoints read, neither below zero (zero is judged). */
  endpointRule: boolean;
  /** Every `tone()` key of the row. */
  keys: string[];
  /** Every Coverage field id of the row (module ids and typed ids). */
  fields: string[];
}

export const DIRECTION_RULES: readonly DirectionRule[] = [
  {
    direction: "lower",
    endpointRule: true,
    keys: ["leverage"],
    fields: ["cp-1/leverage/total-debt-ebitda", "cp-1/coverage-data/gross-leverage"],
  },
  {
    direction: "lower",
    endpointRule: true,
    keys: ["net_leverage"],
    fields: ["cp-1/leverage/net-debt-ebitda", "cp-1/coverage-data/net-leverage"],
  },
  // Library-only metric today; empty `fields` keeps exact Coverage/Python table parity.
  { direction: "lower", endpointRule: true, keys: ["secured_leverage"], fields: [] },
  {
    direction: "higher",
    endpointRule: true,
    keys: ["coverage", "interestCover"],
    fields: ["cp-1/interest-cover/ebitda-cash-interest", "cp-1/coverage-data/interest-cover"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["undrawn"],
    fields: [
      "cp-1/liquidity/undrawn-committed-facilities",
      "cp-1/coverage-data/undrawn-committed-facilities",
    ],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["committed_resources"],
    fields: ["cp-3c/refinancing-need/committed-resources"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["revenue"],
    fields: ["cp-1/revenue-and-ebitda/revenue", "cp-1/coverage-data/revenue"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["adjusted_ebitda", "reported_ebitda"],
    fields: ["cp-1/revenue-and-ebitda/adjusted-ebitda", "cp-1/coverage-data/ebitda-adjusted"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["covenant_headroom"],
    fields: ["cp-4/coverage-data/tightest-test-headroom"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["trigger_headroom"],
    fields: ["cp-2h/coverage-data/notches-to-next-trigger"],
  },
  { direction: "higher", endpointRule: false, keys: ["ebitda_margin"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["added_interest"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["gross_debt"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["netDebt", "net_debt"], fields: [] },
  { direction: "higher", endpointRule: false, keys: ["liquidity"], fields: [] },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["freeCashFlow", "free_cash_flow"],
    fields: [],
  },
];

/** The slug `react_frontend/coverage_typed.field_id` writes for a name: casefold, runs of non-[a-z0-9] to "-", trimmed. */
export const slug = (name: string): string =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");

/** The row of a `tone()` key, or undefined for a key with no row (grey). */
export function ruleOfKey(key: string): DirectionRule | undefined {
  return DIRECTION_RULES.find((row) => row.keys.includes(key));
}

/** The row of a Coverage field id, or of a bare typed base name (any module), or undefined. */
export function ruleOfField(field: string): DirectionRule | undefined {
  const bare = `/coverage-data/${slug(field)}`;
  return DIRECTION_RULES.find((row) =>
    row.fields.some((id) => id === field || (!field.includes("/") && id.endsWith(bare))),
  );
}

export type RuleVerdict = "better" | "worse" | "flat" | "none";

/** An endpoint's sign (-1, 0, 1), or null where it was not read. */
export type EndpointSign = number | null;

/**
 * The verdict of one change by the rule. `sign` is the sign of the change (null: unreadable). `endpoints` is
 * "alone" when the caller passes none (the direction is read by itself), else the two endpoints' signs; a row
 * with the endpoint rule has no direction when either is unread or below zero. No change is `flat`.
 */
export function judge(
  row: Pick<DirectionRule, "direction" | "endpointRule">,
  sign: number | null,
  endpoints: "alone" | readonly EndpointSign[],
): RuleVerdict {
  if (sign === null) return "none";
  if (row.endpointRule && endpoints !== "alone" && endpoints.some((s) => s === null || s < 0))
    return "none";
  if (sign === 0) return "flat";
  return sign > 0 === (row.direction === "higher") ? "better" : "worse";
}
