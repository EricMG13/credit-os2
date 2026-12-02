import { render, screen } from "@testing-library/react";
import { ButtonGroup, ButtonGroupItem } from "./button-group";

const SIZE_CLASSES = {
  sm: ["gap-1.5", "px-3.5", "py-2", "text-sm"],
  md: ["gap-1.5", "px-4", "py-2.5", "text-sm"],
  lg: ["gap-2", "px-4.5", "py-2.5", "text-md"],
} as const;

describe("ButtonGroup", () => {
  it.each(["sm", "md", "lg"] as const)(
    "G-18: draws no shadow or ring at size %s and keeps its size classes",
    (size) => {
      const { container } = render(
        <ButtonGroup size={size} aria-label="View">
          <ButtonGroupItem id="a">One</ButtonGroupItem>
          <ButtonGroupItem id="b">Two</ButtonGroupItem>
        </ButtonGroup>,
      );
      const everything = [container, ...container.querySelectorAll("*")];
      for (const el of everything) {
        expect(el.getAttribute("class") ?? "").not.toMatch(/(^|\s|:)(shadow-|ring-|ring(\s|$))/);
      }
      const item = screen.getByRole("radio", { name: "One" });
      for (const cls of SIZE_CLASSES[size]) expect(item).toHaveClass(cls);
      expect(item).toHaveClass("focus-visible:outline-2", "focus-visible:outline-offset-2");
      // the edge is a 1 px border on the before layer
      expect(item).toHaveClass("before:border", "before:border-border-control");
    },
  );
});
