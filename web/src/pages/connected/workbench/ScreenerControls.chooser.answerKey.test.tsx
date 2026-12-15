import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { ScreenerControls } from "./ScreenerControls";

function Chooser({ toggled }: { toggled: (id: string) => void }) {
  const [activeIds, setActiveIds] = useState(["issuer.name"]);
  return (
    <ScreenerControls
      totalCount={1}
      mode="instruments"
      activeIds={activeIds}
      onMode={() => {
        throw new Error("The column chooser must not change screener mode");
      }}
      onToggleCol={(id) => {
        toggled(id);
        setActiveIds((ids) => (ids.includes(id) ? ids.filter((one) => one !== id) : [...ids, id]));
      }}
    />
  );
}

it("replaces the native details and its motion opt-out", () => {
  const { container } = render(<Chooser toggled={vi.fn()} />);
  expect(container.querySelector("details, summary, .motion-none")).toBeNull();
});

it("keeps the checkbox list inline and returns focus to Columns on Escape", () => {
  const toggled = vi.fn();
  const { container } = render(<Chooser toggled={toggled} />);
  const trigger = screen.getByRole("button", { name: "Columns (1)" });
  expect(trigger).toHaveAttribute("title", "Customize columns");
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  const id = trigger.getAttribute("aria-controls");
  expect(id).toMatch(/\S/u);
  expect(screen.queryByRole("checkbox", { name: "FIGI" })).not.toBeInTheDocument();

  trigger.focus();
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  const panel = document.getElementById(id ?? "");
  const chooser = trigger.closest(".cs-cov-chooser");
  expect(container).toContainElement(panel);
  expect(chooser).toContainElement(panel);
  if (!panel) throw new Error("Columns button does not control the inline checkbox panel");

  const figi = within(panel).getByRole("checkbox", { name: "FIGI" });
  expect(figi).not.toBeChecked();
  figi.focus();
  fireEvent.click(figi);
  expect(toggled).toHaveBeenCalledExactlyOnceWith("rv.FIGI");
  expect(figi).toBeChecked();
  expect(trigger).toHaveAccessibleName("Columns (2)");
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  fireEvent.keyDown(figi, { key: "Escape" });
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveFocus();
  expect(screen.queryByRole("checkbox", { name: "FIGI" })).not.toBeInTheDocument();
});
