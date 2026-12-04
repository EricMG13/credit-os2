import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ForecastCaseSwitch } from "./ForecastHeader";

afterEach(cleanup);

const CASES = [
  { name: "Base", rawGroup: "Base", hatched: false },
  {
    name: "Upside",
    rawGroup: "Upside",
    hatched: true,
    absent: "not in this run",
    mode: "missing" as const,
  },
  { name: "Downside", rawGroup: "Downside", hatched: false },
];

// E-RP-05 (RP-052)
it("disables a chip for an absent case for pointer and keyboard and skips it on arrow keys", () => {
  const onSelect = vi.fn();
  render(<ForecastCaseSwitch cases={CASES} current="Base" onSelect={onSelect} />);
  const absent = screen.getByRole("radio", { name: "Upside: not in this run" });
  expect(absent).toHaveAttribute("aria-disabled", "true");
  expect(absent).not.toHaveAttribute("aria-checked", "true");
  expect(absent.className).toMatch(/gap-hatch/);
  fireEvent.click(absent);
  fireEvent.keyDown(absent, { key: "Enter" });
  expect(onSelect).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByRole("radio", { name: "Base" }), { key: "ArrowRight" });
  expect(onSelect).toHaveBeenCalledExactlyOnceWith("Downside");
});
