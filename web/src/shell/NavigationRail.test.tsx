import { fireEvent, render, screen } from "@testing-library/react";
import { MotionConfig, visualElementStore } from "motion/react";
import { expect, it, vi } from "vitest";
import { NavigationRail, railLinks } from "./NavigationRail";

it.each(["always", "user"] as const)(
  "uses the appropriate layout id when the rail highlight moves (reducedMotion=%s)",
  (reducedMotion) => {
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
