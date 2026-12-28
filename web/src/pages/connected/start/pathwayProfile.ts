/** What a pathway card says about typical run time (spec 2026-12-07-last-items 6.1A, D424). */

/** "~N min" under 60 minutes, "~H h M min" from 60; null when untimed or invalid. */
export function typicalTime(minutes: number | null | undefined) {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes) || minutes <= 0) {
    return null;
  }
  return minutes < 60
    ? `~${String(minutes)} min`
    : `~${String(Math.floor(minutes / 60))} h ${String(minutes % 60)} min`;
}
