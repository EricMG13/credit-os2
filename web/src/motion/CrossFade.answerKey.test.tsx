import assert from "node:assert/strict";
import { useContext, useId, type Context, type ComponentType, type ReactNode } from "react";
import { render, screen, waitFor } from "@testing-library/react";

// Allow the key to run before the module exists and report the missing component directly.
const modules = import.meta.glob<{
  CrossFade: ComponentType<{ stateKey: string; children: ReactNode }>;
  CrossFadeSwapContext: Context<boolean>;
}>("./CrossFade.tsx", { eager: true });

function Example({ state, instance = "same" }: { state: string | null; instance?: string }) {
  const implementation = modules["./CrossFade.tsx"];
  assert.ok(implementation, "S16a CrossFade module is missing");
  const { CrossFade, CrossFadeSwapContext } = implementation;

  return (
    <CrossFade key={instance} stateKey={state ?? "empty"}>
      {state === null ? null : <Choice name={state} swapContext={CrossFadeSwapContext} />}
    </CrossFade>
  );
}

function Choice({ name, swapContext }: { name: string; swapContext: Context<boolean> }) {
  const id = useId();
  const swapped = useContext(swapContext);
  return (
    <div data-choice={name} data-swapped={String(swapped)}>
      <label htmlFor={id}>{name}</label>
      <input id={id} />
    </div>
  );
}

const leaving = (root: HTMLElement) => root.querySelectorAll('[data-motion="leaving"]');
const choices = (root: HTMLElement) => root.querySelectorAll("[data-choice]");

it("keeps one accessible choice during a swap and preserves unique label targets", async () => {
  const { container, rerender } = render(<Example state="First" />);
  expect(choices(container)[0]).toHaveAttribute("data-swapped", "false");
  const first = screen.getByLabelText("First");

  rerender(<Example state="Second" />);
  const second = screen.getByLabelText("Second");
  expect(choices(container)).toHaveLength(2);
  expect(leaving(container)).toHaveLength(1);
  expect(leaving(container)[0]).toHaveAttribute("inert");
  expect(leaving(container)[0]).toHaveAttribute("aria-hidden", "true");
  expect(leaving(container)[0]).toContainElement(first);
  expect(screen.getAllByRole("textbox")).toEqual([second]);
  expect(second.closest("[data-choice]")).toHaveAttribute("data-swapped", "true");
  const ids = Array.from(container.querySelectorAll("[id]"), (node) => node.id);
  expect(ids).toContain(first.id);
  expect(ids).toContain(second.id);
  expect(new Set(ids).size).toBe(ids.length);
  expect(container.querySelector("[role]")).toBeNull();

  await waitFor(() => {
    expect(choices(container)).toHaveLength(1);
  });
  expect(choices(container)[0]).toHaveAttribute("data-choice", "Second");
  expect(choices(container)[0]).toHaveAttribute("data-swapped", "true");
});

it("replaces the leaving choice when a second swap starts before the first ends", async () => {
  const { container, rerender } = render(<Example state="First" />);
  rerender(<Example state="Second" />);
  expect(leaving(container)[0]).toContainElement(screen.getByLabelText("First"));

  rerender(<Example state="Third" />);
  expect(choices(container)).toHaveLength(2);
  expect(leaving(container)).toHaveLength(1);
  expect(leaving(container)[0]).toContainElement(screen.getByLabelText("Second"));
  expect(screen.queryByLabelText("First")).toBeNull();
  await waitFor(() => {
    expect(leaving(container)).toHaveLength(0);
  });
  expect(choices(container)).toHaveLength(1);
  expect(screen.getByRole("textbox", { name: "Third" })).toBeInTheDocument();
});

it("removes the entire cell after fading to null and enters alone from null", async () => {
  const { container, rerender } = render(<Example state="First" />);
  rerender(<Example state={null} />);
  expect(leaving(container)[0]).toContainElement(screen.getByLabelText("First"));
  await waitFor(() => expect(container).toBeEmptyDOMElement());

  rerender(<Example state="Second" />);
  expect(leaving(container)).toHaveLength(0);
  expect(choices(container)).toHaveLength(1);
  expect(choices(container)[0]).toHaveAttribute("data-swapped", "true");
});

it("drops the previous choice immediately when CrossFade itself is rekeyed", () => {
  const { container, rerender } = render(<Example state="First" />);
  rerender(<Example state="Second" instance="new" />);
  expect(leaving(container)).toHaveLength(0);
  expect(choices(container)).toHaveLength(1);
  expect(choices(container)[0]).toHaveAttribute("data-swapped", "false");
  expect(screen.getByRole("textbox", { name: "Second" })).toBeInTheDocument();
});
