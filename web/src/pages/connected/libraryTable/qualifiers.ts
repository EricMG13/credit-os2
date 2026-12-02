import type { LibraryTableRow } from "./model";

const WITHIN_PERIOD =
  "Timing falls within the recorded period; the exact date is unresolved.";
export const UNPLACED =
  "Some dated rows in this report could not be placed on the Calendar, so an earlier date may exist.";

/** The sentences that qualify a next event, as the old row wrote them; none when no flag is set. */
export function qualifierSentences(nextEvent: LibraryTableRow["nextEvent"]): string[] {
  return [
    ...(nextEvent?.withinRecordedPeriod ? [WITHIN_PERIOD] : []),
    ...(nextEvent?.unplaced ? [UNPLACED] : []),
  ];
}
