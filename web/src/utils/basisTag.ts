const PHRASES = {
  Reported:
    /\b(?:as[ -]reported|reported basis|reported (?:ebitda|cash interest|debt|leverage|revenue)|statutory basis)\b/i,
  Adjusted: /\b(?:as[ -]adjusted|adjusted basis|adjusted (?:ebitda|debt|leverage|revenue))\b/i,
  Covenant:
    /\b(?:covenant(?:[ -]defined| basis| calculation| ratio)|as defined in the credit agreement)\b/i,
  PF: /\b(?:pro[ -]forma|pf(?: basis)?)\b/i,
  RR: /\b(?:run[ -]rate|rr(?: basis)?)\b/i,
} as const;

/** A single stated basis. Don't guess a primary basis from a mixed-basis caption. */
export function basisTag(writtenBasis: string | null | undefined) {
  if (!writtenBasis) return null;
  // The first clause states the basis; subsequent clauses give calculation and source notes.
  const clause = writtenBasis.split(";", 1)[0]?.trim() ?? "";
  if (/\b(?:not|neither|without)\b/i.test(clause)) return null;
  const matched = (Object.keys(PHRASES) as (keyof typeof PHRASES)[]).filter(
    (tag) => tag.toLowerCase() === clause.toLowerCase() || PHRASES[tag].test(clause),
  );
  return matched.length === 1 ? (matched[0] ?? null) : null;
}
