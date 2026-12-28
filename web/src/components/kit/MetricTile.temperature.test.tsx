import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MetricTile } from "./MetricTile";

afterEach(cleanup);

it("names a warm dot with the band read in words", () => {
  const { container } = render(
    <MetricTile
      label="Gross leverage"
      value="6.57x"
      period="FY24"
      temperature={{ level: "warm", band: "5.5x–7.0x warm band" }}
      source={null}
    />,
  );
  expect(container.querySelector("[data-temperature]")).toHaveAttribute(
    "aria-label",
    "warm: 5.5x to 7.0x band",
  );
});

it("names a hot dot with its level first and uses the hot colour", () => {
  const { container } = render(
    <MetricTile
      label="Gross leverage"
      value="7.20x"
      period="FY24"
      temperature={{ level: "hot", band: "7.0x and above: hot band" }}
      source={null}
    />,
  );
  const dot = container.querySelector("[data-temperature='hot']");
  expect(dot).toHaveAttribute("aria-label", "hot: 7.0x and above: hot band");
  expect(dot).toHaveClass("bg-pastel-red-ink");
});
