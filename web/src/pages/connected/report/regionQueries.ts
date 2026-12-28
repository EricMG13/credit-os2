import { screen, within } from "@testing-library/react";

/**
 * For tests only. A module page names several regions alike: the module header and the bento grid
 * share the module's name, and a card that draws its own tile and can expand names its region
 * beside that tile's. These return the one a test means: the header (first) or the card's tile (last).
 */
export function headerRegion(name?: string | RegExp): HTMLElement {
  const [first] = screen.getAllByRole("region", { name });
  if (!first) throw new Error(`no region named ${String(name)}`);
  return first;
}

export function regionNamed(name?: string | RegExp): HTMLElement {
  const found = screen.getAllByRole("region", { name });
  const last = found[found.length - 1];
  if (!last) throw new Error(`no region named ${String(name)}`);
  return last;
}

/**
 * For tests only. A fixed-slot card is the one region of its name, and the tile drawn inside it
 * takes none; this returns that tile (the element headed `name` inside the region) and throws
 * where no tile is drawn inside, so a test cannot pass against the card alone (G-6 one region per card).
 */
export function tileNamed(name: string): HTMLElement {
  const region = regionNamed(name);
  const [heading] = within(region).queryAllByRole("heading", { name });
  const tile = heading?.closest<HTMLElement>(".cs-report-tile");
  if (!tile) throw new Error(`no tile headed ${name} inside the region ${name}`);
  return tile;
}
