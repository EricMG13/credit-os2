import { RUN_LINE_HEIGHT } from "./parts";

/** Heights in px the page measures once drawn; a row that is not drawn keeps the last measure. */
export type Measured = { header: number; group: number; runsPad: number };

/** Read before the first draw; a measure of 0 (no layout) never replaces a value. */
export const FIRST_MEASURE: Measured = { header: 40, group: 40, runsPad: 16 };

const heightOf = (element: Element | null | undefined) =>
  element?.closest("tr")?.getBoundingClientRect().height ?? 0;

/** The header row, a group-header row, and a runs row's padding (its height less its run lines). */
export function readMeasured(box: HTMLElement, previous: Measured): Measured {
  const header = box.querySelector("thead tr")?.getBoundingClientRect().height ?? 0;
  const group = heightOf(box.querySelector("[data-full-row='group']"));
  const runs = box.querySelector("[data-full-row='runs']");
  const lines = runs?.querySelectorAll("li").length ?? 0;
  const pad = heightOf(runs) - lines * RUN_LINE_HEIGHT;
  return {
    header: header > 0 ? header : previous.header,
    group: group > 0 ? group : previous.group,
    runsPad: runs && pad >= 0 && heightOf(runs) > 0 ? pad : previous.runsPad,
  };
}

export const sameMeasure = (a: Measured, b: Measured) =>
  a.header === b.header && a.group === b.group && a.runsPad === b.runsPad;
