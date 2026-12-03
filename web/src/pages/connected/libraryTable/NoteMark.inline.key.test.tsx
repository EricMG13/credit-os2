import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { NoteMark } from "./NoteMark";

/*
 * Answer key, S5 r2 L-S5c part b (C-D3-6 rider): NoteMark's words open inline, under the control,
 * so its button announces an expanded state and no dialog popup: no `aria-haspopup`, and
 * `aria-expanded` "false" closed, "true" open. Controller-owned; the implementer does not edit it.
 */

afterEach(cleanup);

function mark() {
  render(<NoteMark label="Show the note" text="A note on the figure." state="note" />);
  return screen.getByRole("button", { name: "Show the note" });
}

describe("NoteMark's trace button", () => {
  it("announces no popup, and is collapsed while closed", () => {
    const button = mark();
    expect(button.hasAttribute("aria-haspopup")).toBe(false);
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("is expanded after a click, and still announces no popup", () => {
    const button = mark();
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(button.hasAttribute("aria-haspopup")).toBe(false);
    expect(screen.getByText("A note on the figure.")).toBeTruthy();
  });

  it("is collapsed again after Escape", () => {
    const button = mark();
    fireEvent.click(button);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("A note on the figure.")).toBeNull();
  });

  it("is collapsed again after a press outside", () => {
    const button = mark();
    fireEvent.click(button);
    fireEvent.pointerDown(document.body);
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("A note on the figure.")).toBeNull();
  });
});
