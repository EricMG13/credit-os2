import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ComponentType, PropsWithChildren } from "react";
import { expect, it } from "vitest";
import { MotionRoot } from "@/motion/MotionRoot";

const modules = import.meta.glob<{
  Expanding: ComponentType<PropsWithChildren<{ summary: string }>>;
  ExpandingPanel: ComponentType<PropsWithChildren<{ id: string; open: boolean }>>;
}>("./Expanding.tsx", { eager: true });

function kit() {
  const expanding = modules["./Expanding.tsx"];
  if (!expanding) throw new Error("D646: the Expanding disclosure kit is missing");
  return expanding;
}

function controlledPanel(trigger: HTMLElement) {
  const id = trigger.getAttribute("aria-controls");
  const panel = id && document.getElementById(id);
  if (!panel) throw new Error("The trigger must control a mounted panel via aria-controls");
  return panel;
}

it("D646: its summary button toggles one mounted panel and hides its closed controls", async () => {
  const { Expanding } = kit();
  render(
    <MotionRoot>
      <Expanding summary="Recorded terms">
        <a href="#terms">Loan terms</a>
      </Expanding>
    </MotionRoot>,
  );
  const trigger = screen.getByRole("button", { name: "Recorded terms" });
  const panel = controlledPanel(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(panel).toHaveAttribute("hidden", "until-found");
  const link = within(panel).getByText("Loan terms");
  expect(screen.queryByRole("link", { name: "Loan terms" })).toBeNull();

  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(await screen.findByRole("link", { name: "Loan terms" })).toBe(link);

  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await waitFor(() => expect(panel).toHaveAttribute("hidden", "until-found"));
  expect(link).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Loan terms" })).toBeNull();
});

it("D646: beforematch opens the closed panel and updates its trigger", async () => {
  const { Expanding } = kit();
  render(
    <MotionRoot>
      <Expanding summary="Recorded terms">
        <a href="#terms">Loan terms</a>
      </Expanding>
    </MotionRoot>,
  );
  const trigger = screen.getByRole("button", { name: "Recorded terms" });
  const panel = controlledPanel(trigger);
  expect(panel).toHaveAttribute("hidden", "until-found");
  fireEvent(panel, new Event("beforematch", { bubbles: true }));
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  await waitFor(() => expect(panel).not.toHaveAttribute("hidden"));
  expect(within(panel).getByRole("link", { name: "Loan terms" })).toBeInTheDocument();
});

it("D646: a detached trigger addresses the same ExpandingPanel as open changes", async () => {
  const { ExpandingPanel } = kit();
  const view = (open: boolean) => (
    <MotionRoot>
      <button type="button" aria-expanded={open} aria-controls="summary-panel">
        {open ? "Hide table" : "Show table"}
      </button>
      <ExpandingPanel id="summary-panel" open={open}>
        <a href="#table">Table source</a>
      </ExpandingPanel>
    </MotionRoot>
  );
  const { rerender } = render(view(false));
  const trigger = screen.getByRole("button", { name: "Show table" });
  const panel = controlledPanel(trigger);
  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(screen.queryByRole("link", { name: "Table source" })).toBeNull();

  rerender(view(true));
  expect(screen.getByRole("button", { name: "Hide table" })).toBe(trigger);
  expect(controlledPanel(trigger)).toBe(panel);
  expect(await within(panel).findByRole("link", { name: "Table source" })).toBeInTheDocument();

  rerender(view(false));
  expect(controlledPanel(trigger)).toBe(panel);
  await waitFor(() => expect(panel).toHaveAttribute("hidden", "until-found"));
  expect(screen.queryByRole("link", { name: "Table source" })).toBeNull();
});
