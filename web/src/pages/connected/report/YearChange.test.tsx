import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { YearChange } from "./YearChange";

afterEach(cleanup);

const draw = (change: string) =>
  render(
    <YearChange
      metricKey="leverage"
      change={change}
      unit="x"
      prior="FY2023"
      current="4.4"
      priorValue="4.2"
    />,
  );

it("draws a readable change as a badge named with its direction and tone (G-7)", () => {
  draw("0.2");
  expect(screen.getByRole("img")).toHaveAccessibleName("rose 0.20x compared with FY23, worse");
});

it.each(["+0.3", "(0.3)", "+1.2pp", "n/a"])(
  "draws no badge, and never 'unchanged', for the unreadable sign %s (L-1)",
  (change) => {
    const { container } = draw(change);
    expect(screen.queryByRole("img")).toBeNull();
    expect(container.textContent).not.toMatch(/unchanged/u);
    // Where the change reads at all, its text is drawn plain.
    if (container.textContent) expect(container.textContent).toMatch(/vs FY23|pp/u);
  },
);
