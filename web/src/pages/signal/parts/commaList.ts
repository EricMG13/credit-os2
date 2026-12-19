/**
 * A comma-separated field's list. The service stores a value holding a comma verbatim, so a field
 * whose text is still the seed's joined text posts the seed list unchanged; any other text is
 * split on commas.
 */
export function commaList(text: string, seed: readonly string[] | undefined): string[] {
  if (seed !== undefined && text.trim() === seed.join(", ").trim()) return [...seed];
  return text
    .split(",")
    .map((word) => word.trim())
    .filter((word) => word !== "");
}
