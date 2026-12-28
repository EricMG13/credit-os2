import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { MetricTile } from "./MetricTile";

afterEach(cleanup);

it("keeps the source button outside the link and names the link by the label alone", () => {
  render(
    <MetricTile
      label="Revenue"
      value="2,250"
      period="FY24"
      href="#modules/CP-1"
      source={<button type="button">src</button>}
    />,
  );
  const link = screen.getByRole("link");
  expect(link.querySelector("button")).toBeNull();
  expect(screen.getByRole("link", { name: "Revenue" })).toBe(link);
  expect(screen.getByRole("button", { name: "src" })).toBeInTheDocument();
});
