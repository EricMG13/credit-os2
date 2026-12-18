// Canvas pixels per CSS pixel: the device's own ratio, at most 2, and never more than 4,000,000 pixels.
const MOST_PIXELS = 4_000_000;
const MOST_RATIO = 2;

export function canvasRatio(width: number, height: number, deviceRatio: number): number {
  const area = Math.max(width * height, 1);
  const device = deviceRatio > 0 ? deviceRatio : 1;
  return Math.min(device, MOST_RATIO, Math.sqrt(MOST_PIXELS / area));
}

/** The window's size in CSS pixels, less the scroll bar the page now has beside its canvas. */
export function viewportSize() {
  const width = document.documentElement.clientWidth || window.innerWidth;
  return { width, height: window.innerHeight };
}
