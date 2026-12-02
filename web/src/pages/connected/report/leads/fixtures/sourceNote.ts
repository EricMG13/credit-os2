/**
 * G-8: a tile's notes are read from its source control, not under the figure. These open that
 * control and read what it says; the words asserted are the ones the module wrote.
 */
import { fireEvent, screen, within } from "@testing-library/react";
import { expect } from "vitest";

/** The tile's source controls: the evidence link, or the button that opens its notes. */
export function sourceControls(tile: HTMLElement): HTMLElement[] {
  return [
    ...within(tile).queryAllByRole("link", { name: /^Source for / }),
    ...within(tile).queryAllByRole("button", { name: /^Sources ·/ }),
  ];
}

/** Opens the tile's notes dialog and returns queries within it. */
export function openSources(tile: HTMLElement) {
  fireEvent.click(within(tile).getByRole("button", { name: /^Sources ·/ }));
  return within(screen.getByRole("dialog"));
}

/** Closes the dialog `openSources` opened. */
export function closeSources(): void {
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /close/i }));
}

/** Asserts the note, word for word, in the tile's dialog, then closes it. */
export function expectNote(tile: HTMLElement, note: string): void {
  const dialog = openSources(tile);
  expect(dialog.getByText(note)).toBeInTheDocument();
  closeSources();
}

/** What the tile's dialog says, read after opening it and closing it again. */
export function sourcesText(tile: HTMLElement): string {
  openSources(tile);
  const text = screen.getByRole("dialog").textContent;
  closeSources();
  return text;
}
