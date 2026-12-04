/**
 * Whether a run states a sector. The store writes the placeholder "Unclassified" when a run has none
 * (`coverage_peers._PLACEHOLDER_SECTOR`), so that and blank mean "none stated".
 */
export const sectorStated = (sector: string | null | undefined): sector is string =>
  sector !== null &&
  sector !== undefined &&
  !["", "unclassified"].includes(sector.trim().toLowerCase());
