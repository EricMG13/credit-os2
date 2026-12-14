import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MotionConfig, visualElementStore } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { NavigationRail, railLinks } from "./NavigationRail";

function renderRail(reducedMotion: "always" | "user" = "user") {
  render(
    <MotionConfig reducedMotion={reducedMotion}>
      <NavigationRail
        links={railLinks()}
        current="library"
        pinned={false}
        togglePinned={vi.fn()}
        compact={false}
        toggleDensity={vi.fn()}
        theme="light"
        setTheme={vi.fn()}
        account={null}
        symbol="./symbol.svg"
      />
    </MotionConfig>,
  );
  return screen.getByRole("navigation", { name: "Areas" });
}

function moveToBlankRailSpace(nav: HTMLElement, from: HTMLElement) {
  const railContent = nav.querySelector(".cs-rail-content");
  if (!railContent) throw new Error("Missing rail content");
  fireEvent.pointerOut(from, { pointerType: "mouse", relatedTarget: railContent });
  fireEvent.pointerOver(railContent, { pointerType: "mouse", relatedTarget: from });
}

afterEach(() => {
  vi.restoreAllMocks();
});

it.each(["always", "user"] as const)(
  "uses the appropriate layout id when the rail highlight moves (reducedMotion=%s)",
  (reducedMotion) => {
    renderRail(reducedMotion);

    const coverage = screen.getByRole("link", { name: "Coverage" });
    const library = screen.getByRole("link", { name: "Library" });
    for (const link of [coverage, library]) {
      fireEvent.pointerOver(link, { pointerType: "mouse" });
      const marker = link.querySelector("[data-motion]");
      const visualElement = marker && visualElementStore.get(marker);
      expect(visualElement).toBeTruthy();
      const layoutId = visualElement?.getProps().layoutId;
      if (reducedMotion === "always") expect(layoutId).toBeUndefined();
      else expect(layoutId).toMatch(/\S/);
    }
  },
);

it("clears the hover highlight on blank rail space while the rail stays expanded", () => {
  const nav = renderRail();
  const coverage = screen.getByRole("link", { name: "Coverage" });
  fireEvent.pointerOver(coverage, { pointerType: "mouse" });
  expect(nav.querySelector("[data-motion]")?.parentElement).toBe(coverage);

  moveToBlankRailSpace(nav, coverage);

  expect(nav).toHaveAttribute("data-expanded", "true");
  expect(nav.querySelectorAll("[data-motion]")).toHaveLength(0);
});

it("returns the highlight to the keyboard-focused link on blank rail space", () => {
  const nav = renderRail();
  const library = screen.getByRole("link", { name: "Library" });
  const coverage = screen.getByRole("link", { name: "Coverage" });
  const matches = library.matches.bind(library);
  vi.spyOn(library, "matches").mockImplementation((selector) =>
    selector === ":focus-visible" ? document.activeElement === library : matches(selector),
  );
  act(() => {
    library.focus();
  });
  expect(nav.querySelector("[data-motion]")?.parentElement).toBe(library);

  fireEvent.pointerOver(coverage, { pointerType: "mouse" });
  expect(nav.querySelector("[data-motion]")?.parentElement).toBe(coverage);
  moveToBlankRailSpace(nav, coverage);

  expect(library).toHaveFocus();
  expect(nav.querySelector("[data-motion]")?.parentElement).toBe(library);
});

it("shares the rail stacking context and raises its highlight border in forced colours and print", () => {
  const css = readFileSync(join(import.meta.dirname, "../styles/clean-sheet.css"), "utf8");
  const content = css.match(/^\.cs-rail-content\s*\{([^}]+)\}/m)?.[1];
  const item = css.match(/^\.cs-rail-item\s*\{([^}]+)\}/m)?.[1];
  const highlight = css.match(/^\.cs-rail-highlight\s*\{([^}]+)\}/m)?.[1];

  expect.soft(content).toContain("isolation: isolate;");
  expect.soft(item).not.toMatch(/\bisolate\b/);
  expect.soft(highlight).toContain("forced-colors:z-0");
  expect.soft(highlight).toContain("forced-colors:border-[Highlight]");
  expect.soft(highlight).toContain("print:z-0");
});
