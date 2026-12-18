import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Meter } from "./runMeter";

afterEach(cleanup);

describe("Meter", () => {
  it("uses the chart fill with no cap-band class and clamps width between 0% and 100%", () => {
    render(<Meter value={2} max={4} name="Modules finished" valueText="2 of 4" />);
    const bar = screen.getByRole("progressbar", { name: "Modules finished" });
    expect(bar).toHaveAttribute("aria-valuenow", "2");
    expect(bar).toHaveAttribute("aria-valuemin", "0");
    expect(bar).toHaveAttribute("aria-valuemax", "4");
    expect(bar).toHaveAttribute("aria-valuetext", "2 of 4");
    const fill = bar.firstElementChild as HTMLElement;
    expect(fill).toHaveClass("bg-chart-1");
    expect(fill.className).not.toMatch(/bg-cap-band/);
    expect(fill.style.width).toBe("50%");
    expect(bar.children).toHaveLength(1);
  });

  it.each([
    [-1, 4, "0%"],
    [6, 4, "100%"],
    [2, 0, "0%"],
  ])("clamps %s of %s to %s", (value, max, width) => {
    render(<Meter value={value} max={max} name="m" />);
    const fill = screen.getByRole("progressbar", { name: "m" }).firstElementChild as HTMLElement;
    expect(fill.style.width).toBe(width);
  });
});
