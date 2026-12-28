/** Heights in px the page measures once drawn; a row that is not drawn keeps the last measure. */
export type Measured = { header: number; group: number; runsPad: number; pinned: number };

/** Read before the first draw; a measure of 0 (no layout) never replaces a value. */
export const FIRST_MEASURE: Measured = { header: 40, group: 40, runsPad: 16, pinned: 0 };

const heightOf = (element: Element | null | undefined) =>
  element?.closest("tr")?.getBoundingClientRect().height ?? 0;

/** Each drawn runs row's own height, by display row id (a qualifier line may wrap, so no pad is shared). */
export function readRunsHeights(box: HTMLElement): Record<string, number> {
  const found: Record<string, number> = {};
  for (const element of box.querySelectorAll("[data-full-row='runs'][data-row-id]")) {
    const height = heightOf(element);
    const id = element.getAttribute("data-row-id");
    if (id !== null && height > 0) found[id] = height;
  }
  return found;
}

/** True when `next` holds every height of `held` unchanged and adds none. */
export const sameHeights = (a: Record<string, number>, b: Record<string, number>) =>
  Object.keys(b).every((id) => a[id] === b[id]);

/** The header row, a group-header row and the pinned heading. */
export function readMeasured(box: HTMLElement, previous: Measured): Measured {
  const header = box.querySelector("thead tr")?.getBoundingClientRect().height ?? 0;
  const group = heightOf(box.querySelector("[data-full-row='group']"));
  return {
    header: header > 0 ? header : previous.header,
    group: group > 0 ? group : previous.group,
    // The pinned Issuer heading's width: the box's scroll-padding-left (§1.9.8); 0 until drawn.
    pinned: box.querySelector("thead th")?.getBoundingClientRect().width ?? previous.pinned,
    runsPad: previous.runsPad,
  };
}

export const sameMeasure = (a: Measured, b: Measured) =>
  a.header === b.header && a.group === b.group && a.runsPad === b.runsPad && a.pinned === b.pinned;

/** Available viewport height in px below the box's top edge, floored at `minHeight`. */
export function readBoxHeight(box: HTMLElement, bottomGap: number, minHeight: number): number {
  const room = Math.floor(window.innerHeight - box.getBoundingClientRect().top - bottomGap);
  return Math.max(minHeight, room);
}
