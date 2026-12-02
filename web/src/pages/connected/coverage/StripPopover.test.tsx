import { cleanup, render, screen } from "@testing-library/react";
import { StripPopover } from "./StripPopover";

afterEach(cleanup);

it("tints a button that stands for something in force", () => {
  render(
    <StripPopover label="Rating: BB" name="Rating" active>
      <p>body</p>
    </StripPopover>,
  );
  expect(screen.getByRole("button", { name: "Rating: BB" }).className).toContain("bg-surface-selected");
});

it("leaves an idle button untinted", () => {
  render(
    <StripPopover label="Rating">
      <p>body</p>
    </StripPopover>,
  );
  expect(screen.getByRole("button", { name: "Rating" }).className).not.toContain("bg-surface-selected");
});
