import { screen } from "@testing-library/react";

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
