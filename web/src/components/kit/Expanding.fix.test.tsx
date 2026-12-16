import { act, fireEvent, render, screen } from "@testing-library/react";
import { MotionConfig, MotionGlobalConfig } from "motion/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { Expanding, ExpandingPanel } from "./Expanding";

beforeEach(() => {
  const media = Object.assign(new EventTarget(), { matches: false });
  vi.stubGlobal("matchMedia", () => media);
  MotionGlobalConfig.skipAnimations = false;
});

afterEach(() => {
  MotionGlobalConfig.skipAnimations = true;
  vi.unstubAllGlobals();
});

it("clips the animated panel on screen without making it a scroll container", () => {
  render(
    <Expanding summary="Table of events" defaultOpen>
      Events
    </Expanding>,
  );
  const panelId = screen
    .getByRole("button", { name: "Table of events" })
    .getAttribute("aria-controls");
  expect(document.getElementById(panelId ?? "")).toHaveClass("[@media_screen]:overflow-clip!");
});

it("leaves room for a 2px focus outline with a 2px offset at the open panel's edges", () => {
  render(
    <Expanding summary="Table of events" defaultOpen>
      <button type="button">Next</button>
    </Expanding>,
  );
  const next = screen.getByRole("button", { name: "Next" });
  const panelId = screen
    .getByRole("button", { name: "Table of events" })
    .getAttribute("aria-controls");
  const panel = panelId && document.getElementById(panelId);
  if (!(panel instanceof HTMLElement)) throw new Error("Expected a disclosure panel");

  const space = [0, 0, 0, 0];
  for (
    let node = next.parentElement;
    node && node !== panel.parentElement;
    node = node.parentElement
  ) {
    const style = getComputedStyle(node);
    for (const [index, padding] of [
      style.paddingTop,
      style.paddingRight,
      style.paddingBottom,
      style.paddingLeft,
    ].entries()) {
      space[index] = (space[index] ?? 0) + (parseFloat(padding) || 0);
    }
    if (style.overflow === "hidden" || (style.maskImage && style.maskImage !== "none")) {
      expect(Math.min(...space)).toBeGreaterThanOrEqual(4);
    }
  }
});

it("keeps the focused field and its edited value when motion is reduced", () => {
  const view = (reducedMotion: "user" | "always") => (
    <MotionConfig reducedMotion={reducedMotion}>
      <Expanding summary="Recorded terms" defaultOpen>
        <input aria-label="Panel field" defaultValue="Original" />
      </Expanding>
    </MotionConfig>
  );
  const { rerender } = render(view("user"));
  const field = screen.getByRole("textbox", { name: "Panel field" });
  fireEvent.change(field, { target: { value: "Edited" } });
  act(() => {
    field.focus();
  });

  rerender(view("always"));

  expect(screen.getByRole("textbox", { name: "Panel field" })).toBe(field);
  expect(field).toHaveFocus();
  expect(field).toHaveValue("Edited");
});

it("does not emit a dangling aria-labelledby on ExpandingPanel when labelledBy is omitted", () => {
  render(
    <ExpandingPanel id="detached-unlabelled" open={false} onOpenChange={vi.fn()}>
      <p>Body</p>
    </ExpandingPanel>,
  );
  const panel = document.getElementById("detached-unlabelled");
  if (!panel) throw new Error("Expected detached panel");
  expect(panel).toHaveAttribute("hidden", "until-found");
  expect(panel).toHaveAttribute("aria-hidden", "true");
  expect(panel).not.toHaveAttribute("aria-labelledby");
});

it("wires ExpandingPanel aria-labelledby to its external trigger and opens via beforematch", () => {
  function DetachedDisclosure() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button
          id="detached-trigger"
          type="button"
          aria-expanded={open}
          aria-controls="detached-panel"
          onClick={() => {
            setOpen((current) => !current);
          }}
        >
          Toggle detached panel
        </button>
        <ExpandingPanel
          id="detached-panel"
          open={open}
          onOpenChange={setOpen}
          labelledBy="detached-trigger"
        >
          <p>Panel body</p>
        </ExpandingPanel>
      </>
    );
  }
  render(<DetachedDisclosure />);
  const trigger = screen.getByRole("button", { name: "Toggle detached panel" });
  const panel = document.getElementById("detached-panel");
  if (!panel) throw new Error("Expected detached panel");
  expect(panel).toHaveAttribute("role", "group");
  expect(panel).toHaveAttribute("aria-labelledby", "detached-trigger");
  expect(document.getElementById(panel.getAttribute("aria-labelledby") ?? "")).toBe(trigger);
  expect(panel).toHaveAttribute("hidden", "until-found");

  fireEvent(panel, new Event("beforematch", { bubbles: true }));
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("hidden");

  fireEvent(panel, new Event("beforematch", { bubbles: true }));
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(panel).not.toHaveAttribute("hidden");
});
