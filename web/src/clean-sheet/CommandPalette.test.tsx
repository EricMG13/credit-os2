import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { MotionConfig, visualElementStore } from "motion/react";
import { expect, it, vi } from "vitest";
import { CommandPalette } from "./CommandPalette";

it.each(["always", "user"] as const)(
  "uses the appropriate layout id when the palette highlight moves (reducedMotion=%s)",
  (reducedMotion) => {
    render(
      <MotionConfig reducedMotion={reducedMotion}>
        <CommandPalette
          open
          onClose={vi.fn()}
          items={[
            { id: "library", label: "Library", href: "/", group: "Destinations" },
            { id: "coverage", label: "Coverage", href: "/coverage", group: "Destinations" },
          ]}
        />
      </MotionConfig>,
    );

    fireEvent.keyDown(screen.getByRole("combobox"), { key: "ArrowDown" });
    const option = screen.getByRole("option", { name: "Coverage, Destinations", selected: true });
    const marker = option.querySelector("[data-motion]");
    const visualElement = marker && visualElementStore.get(marker);
    expect(visualElement).toBeTruthy();
    const layoutId = visualElement?.getProps().layoutId;
    if (reducedMotion === "always") expect(layoutId).toBeUndefined();
    else expect(layoutId).toMatch(/\S/);
  },
);

it("shares the palette stacking context and keeps its highlight border distinct", () => {
  const css = readFileSync(join(import.meta.dirname, "../styles/clean-sheet.css"), "utf8");
  const list = css.match(/^\.cs-palette-list\s*\{([^}]+)\}/m)?.[1];
  const option = css.match(/^\.cs-palette-option\s*\{([^}]+)\}/m)?.[1];
  const highlight = css.match(/^\.cs-palette-highlight\s*\{([^}]+)\}/m)?.[1];

  expect.soft(list).toMatch(/\bisolate\b/);
  expect.soft(option).not.toMatch(/\bisolate\b/);
  expect.soft(option).toContain("forced-colors:border-[Canvas]");
  expect.soft(highlight).toContain("forced-colors:z-0");
  expect.soft(highlight).toContain("forced-colors:border-[Highlight]");
  expect.soft(highlight).toContain("print:z-0");
});

it("U12-S02 names searchable types without listing destination names in the input", () => {
  render(
    <CommandPalette
      open
      onClose={vi.fn()}
      items={[
        { id: "library", label: "Library", href: "/", group: "Destinations" },
        { id: "coverage", label: "Coverage", href: "/coverage", group: "Destinations" },
      ]}
    />,
  );
  const input = screen.getByRole("combobox", { name: /search destinations/i });
  expect(input).toHaveAttribute("placeholder", expect.stringMatching(/destinations/i));
  expect(input).not.toHaveAttribute("placeholder", expect.stringMatching(/Library|Coverage/i));
  expect(screen.getByRole("option", { name: "Library, Destinations" })).toBeVisible();
  expect(screen.getByRole("option", { name: "Coverage, Destinations" })).toBeVisible();
});
