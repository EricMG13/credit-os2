// TraceButton describes what it does: a dialog opener says so; an inline toggle says whether its row is open.
import { render, screen } from "@testing-library/react";
import { TraceButton } from "./TraceControl";

describe("TraceButton opens / expanded", () => {
  it("by default announces a dialog and carries no aria-expanded", () => {
    render(<TraceButton label="Show sources" open={() => undefined} />);
    const button = screen.getByRole("button", { name: "Show sources" });
    expect(button.getAttribute("aria-haspopup")).toBe("dialog");
    expect(button.hasAttribute("aria-expanded")).toBe(false);
  });

  it.each([true, false])("inline has no popup and reflects expanded=%s", (expanded) => {
    render(
      <TraceButton
        label="Show sources"
        open={() => undefined}
        opens="inline"
        expanded={expanded}
      />,
    );
    const button = screen.getByRole("button", { name: "Show sources" });
    expect(button.hasAttribute("aria-haspopup")).toBe(false);
    expect(button.getAttribute("aria-expanded")).toBe(String(expanded));
  });
});

it("requires expanded with opens inline, and refuses it otherwise (type level)", () => {
  // @ts-expect-error an inline toggle must state whether it is expanded
  render(<TraceButton label="Show sources" open={() => undefined} opens="inline" />);
  // @ts-expect-error expanded is only for an inline toggle
  render(<TraceButton label="Show sources" open={() => undefined} expanded />);
});
