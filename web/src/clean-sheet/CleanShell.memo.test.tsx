import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type * as CommandPaletteModule from "./CommandPalette";
import type { PaletteDestination } from "./CommandPalette";
import { CleanShell } from "./CleanShell";

const { seenItems, recordItems } = vi.hoisted(() => {
  const items: (readonly PaletteDestination[])[] = [];
  return {
    seenItems: items,
    recordItems: (next: readonly PaletteDestination[]) => {
      items.push(next);
    },
  };
});

vi.mock("./CommandPalette", async (importOriginal) => {
  const actual = await importOriginal<typeof CommandPaletteModule>();
  return {
    ...actual,
    CommandPalette: ({ items }: { items: readonly PaletteDestination[] }) => {
      recordItems(items);
      return null;
    },
  };
});

const SHELL_SECTIONS = [
  { area: "coverage", href: "/coverage" },
  { area: "library", href: "/" },
] as const;
const SHELL_ACTION = { href: "/start", label: "Start run" };
const SHELL_QUICK_ITEMS: readonly PaletteDestination[] = [
  { id: "landing", label: "Platform overview", href: "/landing", group: "Destinations" },
];

afterEach(() => {
  cleanup();
  seenItems.length = 0;
  window.localStorage.removeItem("credit-os:density");
  delete document.documentElement.dataset.theme;
});

describe("CleanShell memoization", () => {
  it("keeps paletteItems referentially stable across unrelated shell state updates", () => {
    const { container } = render(
      <CleanShell
        current="library"
        sections={SHELL_SECTIONS}
        action={SHELL_ACTION}
        quickItems={SHELL_QUICK_ITEMS}
      >
        <p>Workspace body</p>
      </CleanShell>,
    );
    expect(seenItems.length).toBeGreaterThanOrEqual(1);
    const initialItems = seenItems[0];
    expect(initialItems).toBeDefined();
    expect(initialItems?.length).toBeGreaterThan(0);

    const searchButton = screen.getByRole("button", { name: "Search, open command palette" });
    fireEvent.click(searchButton);
    expect(searchButton).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    fireEvent.click(screen.getByRole("button", { name: "Compact" }));
    expect(container.querySelector(".cs-root")).toHaveAttribute("data-density", "compact");

    expect(seenItems.length).toBeGreaterThanOrEqual(3);
    for (const items of seenItems) {
      expect(items).toBe(initialItems);
    }
  });
});
