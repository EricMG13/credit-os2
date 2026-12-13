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
