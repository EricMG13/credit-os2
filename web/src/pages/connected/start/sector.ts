import type { BicsList, Context, LoanId } from "../api";

/** A BICS level 1 name and, when chosen, a level 2 name under it. */
export type SectorPair = { l1: string; l2: string };

const fold = (text: string) => text.trim().toLowerCase();

/** The pair as the served BICS list spells it, or undefined when the list does not hold it. */
export function pairInList(bics: BicsList, l1: string, l2: string): SectorPair | undefined {
  const known = bics.l1.find((name) => fold(name) === fold(l1));
  if (known === undefined) return undefined;
  if (!l2.trim()) return { l1: known, l2: "" };
  const under = bics.l2ByL1[known]?.find((name) => fold(name) === fold(l2));
  return under === undefined ? undefined : { l1: known, l2: under };
}

/**
 * The pair the selects show. The stored level 1 and 2 when set; otherwise an earlier run's
 * free-text sector tried against the list (a level 2 name, then a level 1 name), shown only: the
 * context keeps the text until the analyst chooses.
 */
export function shownSector(bics: BicsList, identity: Context["identity"]): SectorPair {
  if (identity.sector_l1) return { l1: identity.sector_l1, l2: identity.sector_l2 ?? "" };
  const text = fold(identity.sector ?? "");
  if (!text) return { l1: "", l2: "" };
  for (const l1 of bics.l1) {
    const l2 = bics.l2ByL1[l1]?.find((name) => fold(name) === text);
    if (l2 !== undefined) return { l1, l2 };
  }
  const l1 = bics.l1.find((name) => fold(name) === text);
  return { l1: l1 ?? "", l2: "" };
}

/** The identity keys a choice of level 1 and 2 writes; `sector` is level 2, else level 1. */
export function sectorFields({
  l1,
  l2,
}: SectorPair): Pick<Context["identity"], "sector" | "sector_l1" | "sector_l2"> {
  return { sector: l2 || l1, sector_l1: l1, sector_l2: l2 };
}

/** One RV Book loan of the matched issuer, as written, for the checklist. */
export type LoanRow = LoanId & { loanType: string; ranking: string; maturity: string };

export const loanKey = (loan: LoanId) => `${loan.bloomberg_id}\u0000${loan.figi}`;

/** A reply cell as text: the service sends `{text, kind}`, or `{missing: true}` for a blank. */
function cellText(cell: unknown): string {
  const text = (cell as { text?: unknown } | null | undefined)?.text;
  return typeof text === "string" ? text.trim() : "";
}

/**
 * The match reply's loans. A row with neither id is not a loan and a repeated pair is listed once
 * (the service already does both; the context refuses a repeat, so the page holds the same line).
 */
export function loanRows(raw: unknown): LoanRow[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const rows: LoanRow[] = [];
  for (const item of raw as Record<string, unknown>[]) {
    const loan: LoanRow = {
      bloomberg_id: cellText(item.bloombergId),
      figi: cellText(item.figi),
      loanType: cellText(item.loanType),
      ranking: cellText(item.ranking),
      maturity: cellText(item.maturity),
    };
    const key = loanKey(loan);
    if ((!loan.bloomberg_id && !loan.figi) || seen.has(key)) continue;
    seen.add(key);
    rows.push(loan);
  }
  return rows;
}

/** The sponsors the box shows: the names, else an earlier run's single sponsor. */
export function sponsorNames(identity: Context["identity"]): string[] {
  if (identity.sponsors?.length) return identity.sponsors;
  return identity.sponsor?.trim() ? [identity.sponsor.trim()] : [];
}

/** The served list when the service sent none: the selects are then empty, not invented. */
export const NO_BICS: BicsList = { l1: [], l2ByL1: {} };

/** The ids of the loans, as the context carries them. */
export const loanIdsOf = (loans: readonly LoanRow[]): LoanId[] =>
  loans.map(({ bloomberg_id, figi }) => ({ bloomberg_id, figi }));

/** The identity without the named keys (a key left out, not set to a blank). */
export function dropKeys(
  identity: Context["identity"],
  keys: readonly (keyof Context["identity"])[],
): Context["identity"] {
  return Object.fromEntries(
    Object.entries(identity).filter(([key]) => !(keys as readonly string[]).includes(key)),
  ) as Context["identity"];
}
