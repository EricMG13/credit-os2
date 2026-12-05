import { cleanup, render, screen } from "@testing-library/react";
import { StripPopover } from "./StripPopover";

afterEach(cleanup);

it("tints a button that stands for something in force", () => {
  render(
    <StripPopover label="Rating: BB" name="Rating" active>
      <p>body</p>
    </StripPopover>,
  );
  expect(screen.getByRole("button", { name: "Rating: BB" }).className).toContain(
    "bg-surface-selected",
  );
});

it("leaves an idle button untinted", () => {
  render(
    <StripPopover label="Rating">
      <p>body</p>
    </StripPopover>,
  );
  expect(screen.getByRole("button", { name: "Rating" }).className).not.toContain(
    "bg-surface-selected",
  );
});

it("Q-M1: an idle button draws small text in the strong small-text colour, never secondary or tertiary", () => {
  render(
    <StripPopover label="Rating">
      <p>body</p>
    </StripPopover>,
  );
  const { className } = screen.getByRole("button", { name: "Rating" });
  expect(className).not.toContain("text-text-secondary");
  expect(className).not.toContain("text-text-tertiary");
  expect(className).toContain("text-text-small-strong");
});
