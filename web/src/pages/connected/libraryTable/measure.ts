import { RUN_LINE_HEIGHT } from "./parts";

/** Heights in px the page measures once drawn; a row that is not drawn keeps the last measure. */
export type Measured = { header: number; group: number; runsPad: number; pinned: number };

/** Read before the first draw; a measure of 0 (no layout) never replaces a value. */
export const FIRST_MEASURE: Measured = { header: 40, group: 40, runsPad: 16, pinned: 0 };

const heightOf = (element: Element | null | undefined) =>
  element?.closest("tr")?.getBoundingClientRect().height ?? 0;

/** The header row, a group-header row, and a runs row's padding (its height less its run lines). */
export function readMeasured(box: HTMLElement, previous: Measured): Measured {
  const header = box.querySelector("thead tr")?.getBoundingClientRect().height ?? 0;
  const group = heightOf(box.querySelector("[data-full-row='group']"));
  const runs = box.querySelector("[data-full-row='runs']");
  // Each run and each qualifier sentence is one fixed line (RUN_LINE_HEIGHT).
  const lines = runs?.querySelectorAll("li, [data-qualifier]").length ?? 0;
  const pad = heightOf(runs) - lines * RUN_LINE_HEIGHT;
  return {
    header: header > 0 ? header : previous.header,
    group: group > 0 ? group : previous.group,
    // The pinned Issuer heading's width: the box's scroll-padding-left (§1.9.8); 0 until drawn.
    pinned: box.querySelector("thead th")?.getBoundingClientRect().width ?? previous.pinned,
    runsPad: runs && pad >= 0 && heightOf(runs) > 0 ? pad : previous.runsPad,
  };
}

export const sameMeasure = (a: Measured, b: Measured) =>
  a.header === b.header && a.group === b.group && a.runsPad === b.runsPad && a.pinned === b.pinned;
