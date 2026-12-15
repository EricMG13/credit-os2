import assert from "node:assert/strict";
import { act, cleanup, render } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChangeMark } from "./ChangeMark";
import { MARK_HOLD } from "./tokens";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  MotionGlobalConfig.skipAnimations = true;
});

it("gives the edge mark forced-colors border and Highlight classes", () => {
  const { container } = render(
    <div className="relative">
      <ChangeMark signal="arrival" appear variant="edge" />
    </div>,
  );
  const mark = container.querySelector('[data-motion="mark"]');
  assert.ok(mark, "edge mark renders when appear is set");
  expect(mark).toHaveClass(
    "w-0.5",
    "border-l-2",
    "border-action",
    "bg-action",
    "forced-colors:border-[Highlight]",
    "forced-colors:bg-transparent",
    "forced-colors:[forced-color-adjust:none]",
  );
});

it("gives the backing mark forced-colors border, z-index, and Highlight classes", () => {
  const { container } = render(
    <div className="relative">
      <ChangeMark signal="arrival" appear variant="backing" />
    </div>,
  );
  const mark = container.querySelector('[data-motion="mark"]');
  assert.ok(mark, "backing mark renders when appear is set");
  expect(mark).toHaveClass(
    "pointer-events-none",
    "z-0",
    "border",
    "border-transparent",
    "bg-action/10",
    "forced-colors:border-[Highlight]",
    "forced-colors:bg-transparent",
    "forced-colors:[forced-color-adjust:none]",
  );
  expect(mark).not.toHaveClass("-z-10", "bg-action-subtle", "forced-colors:z-0");
});

it("keeps backing mark above an opaque relative card surface", () => {
  const { container } = render(
    <div className="relative bg-surface-card">
      <span>42</span>
      <ChangeMark signal={1} appear variant="backing" />
    </div>,
  );
  const mark = container.querySelector('[data-motion="mark"]');
  assert.ok(mark, "backing mark renders inside opaque card surface");
  expect(mark).toHaveClass("z-0", "bg-action/10", "pointer-events-none");
  expect(mark).not.toHaveClass("-z-10", "bg-action-subtle");
});

it("keeps the same mark DOM node across a mid-hold reduced-motion switch and unmounts after hold", async () => {
  MotionGlobalConfig.skipAnimations = false;
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
  const { container, rerender } = render(
    <div className="relative">
      <ChangeMark signal="a" appear />
    </div>,
  );
  const mark = container.querySelector('[data-motion="mark"]');
  assert.ok(mark, "mark renders when appear is set");

  MotionGlobalConfig.skipAnimations = true;
  rerender(
    <div className="relative">
      <ChangeMark signal="a" appear />
    </div>,
  );
  expect(container.querySelector('[data-motion="mark"]')).toBe(mark);

  await act(async () => {
    await vi.advanceTimersByTimeAsync(MARK_HOLD * 1000);
    await new Promise(requestAnimationFrame);
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
    await new Promise(requestAnimationFrame);
  });
  expect(container.querySelector('[data-motion="mark"]')).toBeNull();
});
