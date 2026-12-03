import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Key } from "./figureParts";

it("the gap legend key is a bullet hidden from assistive technology, its words beside it", () => {
  const { container } = render(<Key tone="gap">Not stated</Key>);
  expect(container.querySelector(".gap-hatch")).toBeNull();
  const marker = container.querySelector("[data-bullet]");
  expect(marker).not.toBeNull();
  expect(marker?.getAttribute("aria-hidden")).toBe("true");
  expect(screen.getByText("Not stated")).toBeVisible();
});

it("a non-gap key draws no bullet marker", () => {
  const { container } = render(<Key tone="primary">Revenue</Key>);
  expect(container.querySelector("[data-bullet]")).toBeNull();
});
