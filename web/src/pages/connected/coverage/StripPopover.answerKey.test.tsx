// S6 Phase B, key K3 (B3): `StripPopover`, the button and popover under every chip and the O-32
// list. Written by hand from phase-b-s2-plan.md section 3.7 and section 6 K3. The implementer does
// not edit, rename, skip or weaken it.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { StripPopover } from "./StripPopover";

afterEach(cleanup);

const tick = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 50));
  });

it("is a button reading its label, with a dialog popup, closed", () => {
  render(
    <StripPopover label="2 with no end date">
      <p>body</p>
    </StripPopover>,
  );
  const button = screen.getByRole("button", { name: "2 with no end date" });
  expect(button).toHaveTextContent("2 with no end date");
  expect(button).toHaveAttribute("aria-haspopup", "dialog");
  expect(button).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByText("body")).toBeNull();
});

it.each([
  ["named by its label", undefined, "Net leverage"],
  ["named by `name`", "Issuers with no end date", "2 with no end date"],
])(
  "pressed, a dialog %s holds the children; Escape removes it and returns focus",
  async (_case, name, label) => {
    render(
      <StripPopover label={label} name={name}>
        <ul>
          <li>Issuer Y</li>
          <li>Issuer Z</li>
        </ul>
      </StripPopover>,
    );
    const button = screen.getByRole("button", { name: label });
    act(() => {
      button.focus();
    });
    fireEvent.click(button);
    const dialog = await screen.findByRole("dialog", { name: name ?? label });
    expect(
      within(dialog)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Issuer Y", "Issuer Z"]);
    expect(button).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(dialog, { key: "Escape" });
    await tick();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).toBe(button);
  },
);
