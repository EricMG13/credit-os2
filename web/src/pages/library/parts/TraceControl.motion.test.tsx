import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { TraceButton } from "./TraceControl";

afterEach(cleanup);

// §1.7.10: the lift sets the CSS `translate` property, which `motion-reduce:transform-none` does not reset,
// so every translate or scale class must be guarded by `motion-safe:`.
it("guards every translate or scale class with motion-safe", () => {
  render(
    <TraceButton label="Show sources" status={{ state: "source", count: 0 }} open={vi.fn()} />,
  );
  const moving = screen
    .getByRole("button")
    .className.split(/\s+/)
    .filter((name) => /translate|scale/.test(name));
  expect(moving.length).toBeGreaterThan(0);
  for (const name of moving) expect(name.startsWith("motion-safe:")).toBe(true);
});
