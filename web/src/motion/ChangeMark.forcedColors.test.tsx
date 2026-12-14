import assert from "node:assert/strict";
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { ChangeMark } from "./ChangeMark";

afterEach(() => {
  cleanup();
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
    "border",
    "border-transparent",
    "bg-action-subtle",
    "forced-colors:z-0",
    "forced-colors:border-[Highlight]",
    "forced-colors:bg-transparent",
    "forced-colors:[forced-color-adjust:none]",
  );
});
