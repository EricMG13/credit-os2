/** What a pathway card says about time and depth (spec 2026-12-07-last-items 6.1A, D424, D425). */

/** "~N min" under 60 minutes, "~H h M min" from 60; null when the service had too few runs. */
export function typicalTime(minutes: number | null | undefined) {
  if (minutes === null || minutes === undefined) return null;
  return minutes < 60
    ? `~${String(minutes)} min`
    : `~${String(Math.floor(minutes / 60))} h ${String(minutes % 60)} min`;
}

/** 1 to 5: `1 + floor(5 * fewer / N)`, `fewer` the pathways with strictly fewer modules. */
export function depthLevel(count: number, counts: readonly number[]) {
  const fewer = counts.filter((other) => other < count).length;
  return counts.length === 0 ? 1 : 1 + Math.floor((5 * fewer) / counts.length);
}
